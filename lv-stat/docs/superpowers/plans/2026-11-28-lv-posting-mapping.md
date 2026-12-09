# 스테이징 LV 서비스 2판(공고 줄 매핑 · 기술별 역량 · 경쟁자 평균) 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 지금 스테이징에 있는 모든 공고의 자격요건·우대사항 줄을 우리 7개 카테고리·이름·갈래에 잇고, GitHub 분석 결과를 변수·기술별로 저장해, 공고마다 다른 역량을 그 공고의 카테고리 축 레이더와 경쟁자(★한 회원) 평균으로 보인다.

**Architecture:** 작업자(Python, `lv-stat/service/`)가 정의 파일 하나로 공고 줄을 분류하고(규칙 → LLM: 누계 $5까지 Sonnet 5.5, 그 뒤 Haiku 5.5) 줄 기록을 서버 파일로 쓰며, 분석 때 기술별·종류별·갈래별 LV를 프로필 2판에 남긴다. 웹(`frontend/`)은 줄 기록과 프로필로 줄 점수·축 값·경쟁자 평균을 그 자리에서 계산한다.

**Tech Stack:** Python 3.10+ 표준 라이브러리(+ 작업자 venv의 `anthropic`, LLM 모듈 `llm.py`만), git, Next.js(이 레포의 판), TypeScript, Playwright, systemd, GitHub Actions.

**Spec:** [lv-stat/docs/superpowers/specs/2026-11-28-lv-posting-mapping-design.md](../specs/2026-11-28-lv-posting-mapping-design.md) (승인 2026-11-28). 1판: [2026-11-27-staging-lv-service.md](2026-11-27-staging-lv-service.md), [CONTRACT.md](../../../service/CONTRACT.md).

## Global Constraints

- 시험 먼저(superpowers:test-driven-development): 실패하는 시험을 쓰고, 실패를 확인하고, 코드를 쓴다.
- Python 3.10에서 돈다. 작업자는 표준 라이브러리만 쓴다. 예외는 LLM 모듈(`llm.py`) 하나이고, 작업자 venv의 `anthropic`(해시 고정, `lv-stat/service/requirements-llm.lock`)을 쓴다.
- `lv-stat/service/s2/`는 설계 3장의 5가지(기술 꼬리표·레포별 날짜·다시 세기 재료·백엔드 가상 사람·모바일 프론트)만 고친다. 변수 계산 규칙과 임계치는 그대로다.
- 공고 글(회사·제목·링크·요건 문장)은 파일·로그·커밋·시험에 넣지 않는다. 관리자 목록만 그때 백엔드에서 읽어 보인다. 시험은 지어낸 줄·합성 레포만 쓴다.
- LLM(2026-11-28 사용자 결정): 누계 사용액 $5까지 `claude-sonnet-5-5`, 그 뒤 `claude-haiku-5-5`, 누계 $10에서 멈춘다. 부르기 전에 '누계 + 이번 호출 상한'으로 모델을 고른다. 구조화 출력, effort `low`, sampling·강제 tool_choice·서버 쪽 fallbacks 없음. Sonnet이 거절하면 그 줄만 Haiku로 한 번 다시, Haiku가 거절하면 failed. 호출 실패는 한 실행 안에서 3번까지 다시(A7), failed 줄은 작업자 시작마다 줄마다 3번까지(A9). 값(100만 토큰당 입력/출력): Sonnet 5.5 $2.00/$10.00, Haiku 5.5 $0.10/$0.50.
- LLM 스위치: Actions 변수 `STAGING_LV_LLM`(기본 꺼짐) → 작업자 환경 `LV_LLM_ENABLED=on|off`. `on`이고 `ANTHROPIC_API_KEY`가 있을 때만 LLM을 부르고, 아니면 규칙만 쓴다. 사용자가 예상 비용을 승인한 뒤에만 켠다.
- 카테고리: Q·S·H 제외. '좁게'(우리 변수가 재는 뜻만). 부록 A 표와 엇갈리는 기술 표(Kafka→E, Redis→D+B, SQL→L+D, Git→없음, 로그인·인증→B, 보안 일반→없음).
- 줄 규칙은 설계 3장 1~9번과 아래 C4 그대로다.
- 경쟁자: 그 공고를 ★한 다른 회원(나·게스트·데모·나와 같은 GitHub 계정 제외), 프로필 2판만, 계정당 한 번, 모든 축에 값이 있는 사람이 3명 이상일 때만, 정수 평균, 다른 회원 id·계정·개별 값은 응답에 없음. 화면 '경쟁자 평균(n명) · 본인 확인 안 됨'.
- 매핑 범위: 지금 스테이징 목록의 공고. 작업자 시작 때와 수동 명령(`--map-postings`)으로만 돈다. 자동 확인(주기 확인)은 하지 않는다.
- 화면 라벨 `2단계 규칙 · LLM 보충 끔 · 제안 기준 · 본인 확인 안 됨`은 그대로 둔다. UI 글은 짧은 한국어.
- 운영(main)은 `CAREER_LV_STAT` off 그대로. 작업자 메모리 400/512MB, 디스크 하한 2GiB 그대로.
- 비밀값·공고 글·지인 계정/레포 이름을 파일·시험·커밋에 넣지 않는다. `.env`는 열지 않는다.
- 커밋 메시지 끝줄: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. 1판 프로필(schema 1)이 남은 회원: 공고 화면이 깨지지 않고 카테고리 LV로 점수를 내며, 이름·갈래 줄은 '모름'과 '다시 분석' 안내를 보인다. 경쟁자 평균에서는 빠진다.
2. 작업자가 잴 수 없는 이름(`detectable`에 없음)이 적힌 줄: 0이 아니라 '모름'이다(거짓 0 금지).
3. 백엔드가 느리거나 일부 공고 상세가 실패: 매핑은 받은 만큼 계속하고 점검 숫자에 실패가 보이며, 분석 요청 대기열을 막지 않는다.
4. LLM 스위치가 꺼졌거나 키가 없거나 누계 $10에 닿음: 남은 줄은 `cause`와 함께 남고(못 정한 줄은 `undecided`, 대체 답이 있는 줄은 그 답) 점검에 보이며, $10을 넘겨 부르지 않는다.
5. 경쟁자 응답: 인원이 3명 미만이면 `reference`도 인원 수도 없고, 어떤 경우에도 다른 회원의 id·계정·개별 값이 없다.

## 영역 사이 약속(C1~C6)

## C1. Definition file (Python only: classifier + worker)

- Path: `lv-stat/service/defs/techs.json`; loader `lv-stat/service/defs.py`.
- `dictVersion`: string, starts "2026-11-28.1".
- Entities: `techs[]` {name, aliases[], kind, categories[], detect{deps[], imports[], files[], configs[]}, detectable: bool}; `kinds[]` {name, words[], members[], categories[]}; `branches[]` {name, category, words[], evidence}; `capabilities[]` {name, categories[] or [], branch: string|null} (= spec appendix A, 62 rows); `exclusions` {qsh_words[], none_words[]}.
- Canonical names are the spec's (e.g. "Spring", "Spring Boot", "React", "AWS", "Kafka", "Redis", "SQL"). Decided conflicts (spec §3): Kafka→["E"], Redis→["D","B"], SQL→["L","D"], Git→[] , login/auth techs→["B"], general security→[] (S).
- The 11 branches (spec §3 rule 6 / appendix A 「종류로」): names `async`, `realtime`, `batch`, `external` (category B; `external` also F), `dataplatform` (E), `mobile` (F), `ml` (A), `llm` (A), `finetune_serving` (A), `mlops` (A), `vision` (A).
- AI coding tools (Cursor, Copilot, Claude Code, …): kind `ai_tool`, category A, handled by rule 7 (not by byTech).

## C2. Line record and posting index (worker writes; web reads; under `<CAREER_DATA_DIR>/lv-stat/lines/`, files 0600, dirs 0700)

- `lineKey` = sha256 hex of the line text after NFC, then runs of Unicode White_Space (25 chars) → one space, then strip characters U+0000–U+0020 at both ends — identical to the backend `SkillCategoryService.fingerprint` (Task A2 owns the vector table); computed on the raw item text BEFORE any "[unit]" prefix.
- `lines/<lineKey>.json`:
```json
{"schema":"lv-stat-line/1","lineKey":"<64 hex>","mapVersion":"<dictVersion>/<rulesVersion>",
 "status":"mapped|excluded|undecided|failed","reason":"qsh|none|null",
 "categories":["B","O"],
 "names":[{"name":"AWS","kind":"cloud","category":"O","relation":"example|choose|all|none"}],
 "kinds":[{"kind":"rdbms","category":"D"}],
 "branches":[{"branch":"llm","category":"A"}],
 "aiTool":false,
 "source":"team|rule|llm","cause":"<null|llm_off|no_key|no_sdk|cap_reached|key_rejected|refusal|…>","attempts":0,"mappedAt":"<ISO8601 Z>"}
```
  - `relation` comes from the team requirement relation (예시→example, 택1→choose, 모두→all, 능력만/none→none).
  - No line text anywhere in these files.
- `lines/postings.json` (posting index):
```json
{"schema":"lv-stat-postings/1","updatedAt":"<ISO Z>",
 "postings":{"<postingId>":{"jobId":"be:<postingId>","lineKeys":["<hex>",...],"mappedAt":"<ISO Z>"}}}
```
  - `lineKeys` = distinct keys of that posting's 필수·우대 lines (all recruit units merged, duplicates once).
- `lines/report.json` (counts only, no text): {schema:"lv-stat-report/1", updatedAt, postings, lines, byStatus{mapped,excluded_qsh,excluded_none,undecided,failed}, bySource{team,rule,llm}, byCategory{L..A}, topNames[[name,count]...], llm{calls, timeouts, inputTokens, outputTokens, cacheWriteTokens, cacheReadTokens, usd, capUsd:10, capReached:bool, byModel, pendingLines, estimateUsd}} (see the report.json note below).
- Spend log: `lv-stat/llm-spend.json` {schema:"lv-stat-spend/1", totalUsd, byModel:{<model>:{calls,timeouts,inputTokens,outputTokens,cacheWriteTokens,cacheReadTokens,usd}}, days:{"YYYY-MM-DD":{calls,timeouts,inputTokens,outputTokens,cacheWriteTokens,cacheReadTokens,usd}}}.
- report.json: the `haiku` field is renamed `llm` {calls, timeouts, inputTokens, outputTokens, cacheWriteTokens, cacheReadTokens, usd, capUsd:10, capReached, byModel, pendingLines, estimateUsd}; it also carries `postingsFailed`, `postingsPending`, `listed`, `listComplete`, `byCause`, `run{startedAt, finishedAt, complete}` (A9). No `lists.json`.

## C3. Profile v2 (worker writes; web reads) — `schema: "lv-stat-profile/2"`

All v1 fields stay (see CONTRACT.md). Additions:
- `dictVersion`: string (C1).
- `phase2`: "done" | "running" | "cut" | "skipped".
- `categories.<C>` adds:
  - `variables`: {<variableName>: {value: number|null, stage: 0..5|null, unknown: bool}}
  - `byTech`: {<canonical name>: {lv: number|null, unknown: int, repos: int}}
  - `byKind`: {<kind name>: {lv, unknown, repos}}
  - `byBranch`: {<branch name>: {lv, unknown, repos}}
  - `byLanguage`: {<language>: {lv, unknown, repos}} (for C ≠ L; L keeps `languages`)
- `usedTechs`: [canonical names I used (my lines), whether or not a value was computed]
- `detectable`: {<C>: [canonical names the worker can measure for C]}
- `aiTool`: {prStage: 0..5, trace: bool}
- Old v1 profiles stay readable by the web; they have none of the above.

## C4. Web line score (TypeScript, frontend/lib/lv-stat/)

For a line record R (C2) and a v2 profile P (C3), the value of category c (0..5, or "unknown"):
1. If R.aiTool and c == "A": P.aiTool.prStage > 0 ? prStage : (P.aiTool.trace ? 0.5 : 0).
2. Else if R.names has entries with category c: for each such name n, candidates = P.categories[c].byTech[n.name]?.lv (for c == "L": P.categories.L.languages[n.name]; for a language name under c ≠ L: byLanguage[n.name]); if n.relation == "example" also P.categories[c].byKind[n.kind]?.lv. Missing value: 0 if n.name ∈ P.detectable[c] (or n is a language for c == L), else "unknown". Value = max of the non-unknown candidates; if all unknown → "unknown".
3. Else if R.branches has entries with category c: max of P.categories[c].byBranch[b]?.lv, missing → 0.
4. Else if R.kinds has entries with category c: max of byKind[k]?.lv, missing → 0.
5. Else: max(P.categories[c].lv, every lv in byTech/byLanguage/byKind/byBranch of c, and for L every languages value); null lv → "unknown".
- Only c ∈ R.categories ∩ {L,O,B,E,D,F,A} with R.status == "mapped" are scored.
- Axis value for c on a posting = round(mean over that posting's lines with a non-unknown c value × 20), integer 0..100; "unknown" lines counted as `unknownLines[c]`.
- v1 profile: rule 5 only with v1 fields (names/branches/kinds/aiTool lines for that c → "unknown", plus a hint to re-analyse).

## C5. Web API additions

- `GET /api/jobs/my-levels` LV_STAT answer (when `CAREER_LV_STAT=on`): rows from our line records (not the team keywords/version); each row keeps the v1 row shape and adds `categoryValues: {<c>: 0..100 | null}` and `unknownCodes: string[]`; the answer adds `axes: {<c>: {score: 0..100, lines: int, unknownLines: int}}` and `reference: {kind: "SAVED_MEMBERS", count: int, axes: {<c>: 0..100}} | null` and `mapping: {status: "mapped"|"not_mapped_yet", lines: int}`.
- Competitor rule (spec §3, §5.4): savers of `job_id` from the web SQLite `saved_jobs`, minus me, guests, the demo account, and any profile whose GitHub login equals mine; v2 profiles only; one per GitHub login (latest analyzedAt); a competitor counts only if every axis of the posting has a non-unknown value for them; shown when count ≥ 3; averages rounded to integers; never ids, logins or individual values in the answer; short in-memory cache (「Claude 임시값」 60 s).
- Mapping check: `GET /api/lv-stat/mapping` (logged-in members): the C2 report fields only (C8 copies them). `GET /api/lv-stat/mapping/lines?status=…` (ADMIN only): the listed lineKeys with posting links and the line text fetched live from the backend detail; never stored.

## C6. Ops

- Secret `STAGING_LV_ANTHROPIC_API_KEY` → deploy writes `ANTHROPIC_API_KEY=` into the worker env file (0600) like the GitHub token; absent → classifier runs rules only.
- Worker venv for the LLM module (`llm.py`) only: `lv-stat/service/requirements-llm.lock` (hash-pinned, `pip install --require-hashes --only-binary=:all:`), created by the deploy script under the release; the rest of the worker stays stdlib.
- Mapping runs: at worker start (new postings, lines whose cause is an LLM-unavailable cause once the LLM can be used, failed lines with fewer than 3 attempts) and by the CLI `<base>/current/venv/bin/python3 -I -u <base>/current/service/worker.py --data-dir <dir> --map-postings [--retry-failed]` for a person with server access. No manual GitHub workflow (workflow_dispatch needs the workflow on `main`, which is off-limits). Failed lines are retried at each worker start up to 3 attempts per line; lines whose cause is an LLM-unavailable cause (`llm_off`, `no_key`, `no_sdk`, `cap_reached`, `key_rejected`) are re-sent once the LLM can be used. No periodic polling (spec §6).
- LLM switch: Actions variable `STAGING_LV_LLM` → `LV_LLM_ENABLED=on|off` in the worker env file (default off).
- Backend base URL: env `LV_BACKEND_URL` (staging default `http://127.0.0.1:18081`).


---

## 작업 차례

번호는 실행 차례다. 괄호 안은 영역 표시(A 분류기, B 작업자 기술별 LV, C 웹, D 배포·확인)이고, 작업 글 안의 참조는 이 표시를 쓴다.

1. D1 — 분석 칸: 결과를 기다리는 중 오류·끊김 한 번은 더 읽는 3번 중 하나로 센다
2. D2 — 작업자 받기·찾기: 디스크 경고 줄에 받기 실패 수, 끊긴 clone은 시간 상한, 옛 이름 레포는 한 번만, 내 커밋 확인 오류는 넣고 계속
3. D3 — 배포 스크립트: 비밀 셸 변수를 내보내지 않음, 데이터 폴더 0700, 실패한 판은 자리를 차지하지 않음, 작업자 자신의 OOM을 적음
4. D4 — CD: 작업자는 lv-stat/service·배포 파일이 바뀔 때만 다시 켬
5. A1 — 정의 파일 읽기 (`defs.py`)
6. A2 — 줄 키·줄 기록·공고 색인 파일 (`lines.py`)
7. A3 — 정의 파일 만들기 1 — 팀 사전과 부록 A (`defs_build.py`, `defs/techs.json`)
8. A4 — 정의 파일 만들기 2 — 이름 표·별칭·코드 탐지·잴 수 있는지
9. A5 — 줄 글 훑기 (`linescan.py`)
10. A6 — 규칙으로 줄 분류 (`classify.py`)
11. A7 — LLM으로 남은 줄 분류 (`llm.py`)
12. A11 — LLM 꾸러미 lock과 진짜 SDK 시험 (`requirements-llm.lock`, `tests/test_llm_sdk.py`)
13. A8 — 스테이징 백엔드 공고 읽기 (`backend_api.py`)
14. A9 — 공고 줄 매핑 실행 (`mapping.py`)
15. A10 — 작업자에 매핑 잇기 (`worker.py`)
16. B1 — 기간 변수에 레포별 날짜 남기기 (고침 2)
17. B2 — AI 연동·기법·기능의 레포별 목록 (고침 3)
18. B3 — 프론트 API 키의 레포별 목록 (고침 3)
19. B4 — 모바일 앱 코드를 프론트엔드 앱에 넣기 (고침 5)
20. B5 — 배포 근거의 대상 이름 — 클라우드 나누기 (고침 1)
21. B6 — 백그라운드 작업 갈래 — 정해진 시간 실행·비동기 (고침 1, 부록 A 49번 '나눠야 함')
22. B7 — 의존성·import 이름 읽기 (`s2/depnames.py`, 순수) — 정의 파일 `detect` 꼴(R3)
23. B8 — 기술 꼬리표 (`s2/techtags.py`, 고침 1) — 모노레포는 빌드 폴더 단위(R20), Review Focus 2(작업자 쪽)
24. B9 — 부분집합 다시 계산 · 변수 값 · AI 도구 값 (`s2/subset.py`)
25. B10 — 프로필 2판의 1단계(analyze) + CONTRACT 프로필
26. B11 — 기술별 계산 2단계 (`phase2.py`, 고침 4) + CONTRACT 2단계 — Review Focus 2(작업자 쪽)
27. B12 — 작업자 순서 — 다음 분석의 1단계 먼저, 다시 시작 (worker.py) + CONTRACT 작업자
28. C1 — 프로필 2판 읽기(1판도 그대로)
29. C2 — 줄 기록·공고 색인·점검 숫자 읽기(약속 C2)
30. C3 — 줄 점수와 축 값(약속 C4)
31. C4 — 경쟁자 평균(서버)
32. C5 — my-levels를 우리 줄 기록으로(약속 C5)
33. C6 — 공고 화면 — 축 값·파란 선·모름
34. C7 — 분석 칸 — 경쟁자 안내·2판 표시
35. C8 — 매핑 점검 숫자 API(로그인한 회원)
36. C9 — 관리자 전용 매핑 줄 목록 API(줄 글은 그때 읽음)
37. C10 — 관리자 LV 줄 매핑 화면
38. D5 — 작업자 LLM venv(anthropic, 해시 고정)를 판마다 만들고 그 python3로 작업자를 돌림
39. D6 — Anthropic 키 Secret과 LLM 스위치 변수를 작업자 환경 파일에, 백엔드 주소를 유닛에 넣음
40. D7 — CI lv-stat 잡이 LLM venv를 해시 고정으로 만들고 LLM 시험을 돌림(0개·건너뜀이면 실패)
41. D8 — 최종 확인: 브랜치 전체 검토, 로컬 통합, 병합, 스테이징(LLM 끄고 매핑, 멈춤, LLM 단계, 화면, 경쟁자), 보고


---

## 파트 D: 배포, CI, 1판에서 넘어온 작은 고침, 최종 확인

D1–D4는 1판 최종 검토와 하드닝에서 미룬 작은 고침이다(설계 5.6 '첫 작업'). **다른 영역보다 먼저 한다.** D1은 `github-lv-analysis.tsx`와 `CONTRACT.md`를, D2는 `analyze.py`를 고친다. 다른 영역의 작업은 그 위에서 고친다. D5–D7은 venv, 키·LLM 스위치, CI 배선이고, D8은 최종 확인이다. 손 GitHub 워크플로(`workflow_dispatch`)는 두지 않는다(R28: 기본 브랜치에 있는 워크플로만 그렇게 돌고, main은 손대지 않는다). 매핑은 작업자가 시작할 때만 돈다. 시험 명령은 레포 뿌리에서 돌린다. Python 시험은 3.12와 `$(uv python find 3.10)` 둘로 돌린다. 앞 작업이 고친 파일(CONTRACT.md·deploy_worker.sh·cd.yml·ci.yml·README·시험 파일)은 줄 번호가 아니라 절 제목·함수 이름·단계 주석으로 위치를 잡는다(R24).

### 넘어온 것: 고른 것과 뺀 것

| 넘어온 항목(1판 하드닝 메모, 계획 '남은 일') | 처리 |
|---|---|
| 하드닝: 결과를 기다리는 중 5xx나 끊김 한 번이 기다림을 끝냄 | D1 |
| 하드닝: cgroup OOM killer가 작업자 자신을 죽일 수 있음(문서) | D3 |
| 하드닝: 디스크 멈춤 경고 줄이 앞의 받기 실패를 세지 않음 | D2 |
| 웹: 200인데 JSON이 아닌 답에 화면이 깨짐 | D1 |
| 웹: 409 때 진행 중 요청을 다시 읽지 않음 | D1 |
| 웹: 폴링 오류 시험이 없음 | D1(시험만) |
| 문서: CONTRACT에 없는 글이 있음, 15분에 6번에 「Claude 임시값」 표시가 없음 | D1(문서) |
| 작업자: 본인 소유 레포 확인에서 NotFound가 아닌 GitHubError면 분석 전체가 실패 | D2(「제안」 그 레포를 넣고 계속) |
| 작업자: 중복 검사를 정식 이름으로 하지 않음 | D2 |
| 작업자: 받기 몫에서 끊긴 clone을 실패로 셈 | D2 |
| 시험: focus 1 시험이 메모를 보지 않음, discover 호출 한도 시험이 없음 | D2(시험만) |
| 배포: token 변수가 export될 수 있음 | D3 |
| 배포: 데이터 폴더가 umask 때문에 0755 | D3 |
| 배포: 실패한 판의 .ready가 5판 자리를 차지함 | D3 |
| 배포: lv-stat/ 어디를 바꿔도 작업자를 다시 켬 | D4 |
| 작업자: LLM을 끈 판의 O·B 모름 정책을 사용자에게 보고 | D8 보고에 넣음 |

**뺀 것(이유):**
- 토큰 만료·거절(401) 처리, pushed_at 순서와 본인 소유 레포를 기본 브랜치로만 거르는 것: 사용자 결정이 필요하다(CLAUDE.md 「미정」 ①②).
- 커밋 검색 2·3쪽 오류가 1쪽 결과까지 버림: `s2/ghapi.py` 쪽 넘기기를 고쳐야 한다. 이 판은 s2/를 5가지만 고친다. 드물다.
- discover가 마감에 묶이지 않음: ghapi 호출마다 마감을 넘겨야 하는 중간 크기 일이다. 보통 몇 초다.
- 건너뛴(skip) 요청이 작업자를 다시 켤 때까지 그 사람을 막음: 요청 파일을 못 쓰는 드문 경우라 새 설계가 필요하다.
- 유닛 강화(ProtectHome·ReadWritePaths·InaccessiblePaths): EC2의 러너 폴더와 자격 증명 경로가 레포에 없어 경로마다 스테이징 확인이 필요하다. 이제 작업자 환경에 유료 키가 들어가므로 2판 확인 뒤 첫 하드닝으로 권한다.
- s2 사본의 큰 레포 timeout·numstat N1·메모리 R5·언어 사전: s2/ 5가지 밖이다.
- 읽지 못하는 요청 파일 하나가 모두의 GET·POST를 500으로 만듦: 드물다. 1판 시험이 500을 고정한다. 고치면 '사람마다 1건' 규칙이 약해질 수 있어 판단이 필요하다.
- 프로필 칸을 그대로 넘김: 프로필 2판(C3)을 읽는 웹 작업이 GET 답 모양을 정할 때 함께 정한다.
- 이름만 남기는 로그에 error.code를 더함: 1판 시험이 '이름만'을 일부러 고정한다(`lv-stat-contract.spec.ts`의 "route logs a profile it cannot read without the file path", "an unexpected error is 500 and the log has the error name only"). 로그 정책을 바꾸는 일이라 새 경로의 기록을 정하는 웹 작업이 함께 정한다.
- 요청·임시 파일이 계속 쌓임: 얼마나 둘지 정해야 한다.
- 포커스·완료 알림 접근성: 화면 설계가 필요하다(폴링 오류 시험은 D1에 넣음).
- e2e가 CI에서 돌지 않음: 팀 frontend 잡과 CI 시간을 정해야 한다. D8에서 로컬 e2e로 확인한다.
- 429를 글로 알아봄: 팀 코드 `store.ts` `rateLimit`이 글만 던진다. 팀 코드를 고쳐야 한다.
- 데모 이메일을 바꿀 수 있는 틈: 경쟁자에서 데모를 빼는 웹 작업(C5)이 가리는 방법을 정할 때 함께 정한다. 회원 id `demo-user`로 가리면 이 틈도 닫힌다.
- /comparison에도 칸을 둘지: 이미 「미정」이다.
- 되돌리기·NRestarts 시험의 빈틈: 무엇이 비었는지 기록이 없다. D3이 되돌리기 시험 2개를 더한다.
- 계획 변경 기록에 Task 1·2가 없음, 공개 문서의 로컬 보관 폴더 경로(`lv-stat/docs/2026-11-14-…md`·`examples/shopmall-eun/README.md`·`pipeline/HANDOFF-20261112.md`): 이 계획이 고치지 않는 파일이다.
- s2lib 머리 설명의 '버림용 스파이크': s2/ 5가지 밖이다.
- 가짜 서버가 중복이고 시간에 민감한 시험이 있음: 동작을 바꾸지 않는 시험 정리라 따로 한다.

---


### Task 1 (D1): 분석 칸: 결과를 기다리는 중 오류·끊김 한 번은 더 읽는 3번 중 하나로 센다

**Files:**
- Modify: `frontend/components/analysis/github-lv-analysis.tsx`: 머리 설명 주석, `extraReads` 위 주석, `State`의 `readError`·`stale` 주석, `received`와 그 위 주석, 새 함수 `isReading`(`errorText` 옆), `send`
- Modify: `frontend/app/api/lv-stat/analysis/route.ts`: `POST`의 `rateLimit(\`lv-stat:${current.id}\`, 6)` 줄 위 주석 한 줄
- Modify: `lv-stat/service/CONTRACT.md`: `## jobs/<jobId>.json`의 '읽는 차례' 줄, 맨 끝 새 절 `## 사용자에게 보이는 글`
- Test: `frontend/tests/lv-stat-analysis.spec.ts`: `describe("analysis screen")`의 `Reply`/`Answer` 타입, `waitEnders` 표, 새 도우미와 시험 5개

**Interfaces:**
- Consumes: 1판 코드뿐이다.
- Produces:
  - 기다림 규칙(R16, CONTRACT '읽는 차례'): 결과를 기다리는 동안에는 **401·404만** 기다림을 끝낸다. 그 밖의 200이 아닌 답, 모양이 다른 200, 끊김은 그 기다림의 한 번으로 센다. 지금 칸의 기다림은 하나다: 요청이 done인데 결과가 그 요청의 것이 아니면 `extraReads`(3)번 더 읽는다. 그런 답이 오면 `stale + 1`, 그 글을 `readError`로 보이고, 요청과 결과는 그대로 둔다. C7의 2단계 기다림(30초, 24번)도 같은 규칙을 쓴다(C7이 그 시험을 더한다).
  - 진행 중 읽기에서 모양이 다른 200은 `연결을 확인해 주세요.`로 보이고 계속 읽는다.
  - POST가 409면 곧바로 GET을 한 번 읽는다.
  - `received(state: State, reply: Reply | null): State` 서명은 그대로다.
  - 새 내부 함수 `isReading(body: unknown): body is { job: LvJob | null; profile: LvProfile | null }`. 모양만 본다: 객체이고 `job`·`profile` 두 칸이 있으며 각각 null이거나 (배열이 아닌) 객체다. 프로필 `schema`는 보지 않는다(서버가 모양이 다른 프로필을 이미 거르고 `LV profile ignored`를 남긴다). 그래서 C7은 타입만 `LvAnyProfile`로 넓힌다(R16).
  - CONTRACT `## 사용자에게 보이는 글`(R19): 사용자가 보는 글의 단일 목록이다.
    - 하위 절: `### 분석 칸`, `### 웹 API 오류(error)`, `### 요청 실패 글(jobs의 error)`, `### 레포 메모(repos.notes)`. 다른 화면의 글은 그 작업이 하위 절을 더한다(예: `### 공고 화면`, `### 매핑 점검`).
    - 줄 하나에 글 하나: `` - `글` — 이름(파일) · 언제 ``. `{n}` 자리는 그대로 둔다. 「Claude 임시값」 숫자가 든 글은 그 표시를 붙인다. 공고 글·계정 이름은 넣지 않는다.
    - 새 글을 더하거나 바꾸는 작업(D2, C6~C10)은 이 절도 고친다. 경쟁자 안내 문장은 C7만 쓴다.

- [ ] **Step 1: 실패하는 시험.** `describe("analysis screen")` 안을 고친다.
  - 타입: `type Raw = { status: number; body: string; contentType: string }; type Answer = Reply | Raw | "lost";`
  - 합성 답: `const notJson: Raw = { status: 200, body: "<html>합성 프록시 쪽</html>", contentType: "text/html" };`
  - `waitEnders`에서 500·끊김 두 항목을 뺀다(401·404 항목과 그 루프 시험은 그대로).
  - 도우미 하나와 시험 다섯 개를 더한다.
```ts
  async function started(page: Page) {
    await account(page, true);
    const api = await analysisApi(page);
    await page.clock.install({ time: loaded });
    await page.goto("/analysis");
    const block = page.getByRole("region", { name: title });
    const start = block.getByRole("button", { name: "분석 시작", exact: true });
    await block.getByPlaceholder("https://github.com/아이디").fill(address);
    await expect(start).toBeEnabled();
    await page.clock.pauseAt(paused);
    return { api, block, start, first: api.calls.get };
  }
  const runFor60s = async (page: Page) => {
    for (let step = 0; step < 12; step++) { await page.clock.runFor(5000); await settle(page); }
  };

  test("while a done job waits for its result, a 500 counts as one of the 3 extra reads: its error shows, reading goes on, and the next read's result shows the summary", async ({ page }) => {
    const { api, block, first, readAgain } = await startedThenDone(page, syntheticProfile("screen-member"));
    await readAgain(1);
    api.answerGet({ status: 500, json: { error: "합성 서버 오류" } });
    await readAgain(2);
    await expect(block.getByRole("alert")).toHaveText("합성 서버 오류");
    await expect(block.getByRole("listitem")).toHaveCount(0);
    api.answerGet(reading({ status: "done", stage: "끝" }, syntheticProfile("screen-member", screenJobId)));
    await readAgain(3);
    await expect(block.getByRole("listitem")).toHaveText(summary);
    await expect(block.getByRole("alert")).toHaveCount(0);
    await runFor60s(page);
    expect(api.calls.get).toBe(first + 3);
  });

  for (const { answer, what } of [
    { answer: "lost" as const, what: "a lost connection" },
    { answer: notJson, what: "a 200 that is not JSON" },
  ]) {
    test(`while a done job waits for its result, ${what} on every extra read stops reading after 3 more reads and asks to check the connection`, async ({ page }) => {
      const { api, block, first, readAgain } = await startedThenDone(page, syntheticProfile("screen-member"));
      await readAgain(1);
      api.answerGet(answer);
      for (let count = 2; count <= 4; count++) await readAgain(count);
      await runFor60s(page);
      expect(api.calls.get).toBe(first + 4);
      await expect(block.getByRole("alert")).toHaveText("연결을 확인해 주세요.");
      await expect(block.getByRole("listitem")).toHaveCount(0);
    });
  }

  test("while a job runs, a 500 shows its error and reading goes on every 5 seconds until an answer clears it", async ({ page }) => {
    const { api, block, start, first } = await started(page);
    await start.click();
    await expect(block.getByRole("status")).toHaveText("대기");
    api.answerGet({ status: 500, json: { error: "합성 서버 오류" } });
    await page.clock.runFor(5000);
    await expect(block.getByRole("alert")).toHaveText("합성 서버 오류");
    await expect(block.getByRole("status")).toHaveText("대기");
    api.answerGet(reading({ status: "running", stage: "색인", progress: { done: 1, total: 3 } }));
    await page.clock.runFor(5000);
    await expect(block.getByRole("status")).toHaveText("색인 (1/3)");
    await expect(block.getByRole("alert")).toHaveCount(0);
    expect(api.calls.get).toBe(first + 2);
  });

  test("while a job runs, a 200 that is not JSON does not break the block: it asks to check the connection and reading goes on", async ({ page }) => {
    const { api, block, start, first } = await started(page);
    await start.click();
    await expect(block.getByRole("status")).toHaveText("대기");
    api.answerGet(notJson);
    await page.clock.runFor(5000);
    await expect(block.getByRole("alert")).toHaveText("연결을 확인해 주세요.");
    await expect(block.getByRole("status")).toHaveText("대기");
    api.answerGet(reading({ status: "running", stage: "색인", progress: { done: 1, total: 3 } }));
    await page.clock.runFor(5000);
    await expect(block.getByRole("status")).toHaveText("색인 (1/3)");
    await expect(block.getByRole("alert")).toHaveCount(0);
    expect(api.calls.get).toBe(first + 2);
  });

  test("a 409 shows the API's error and reads the running job at once, then every 5 seconds", async ({ page }) => {
    const { api, block, start, first } = await started(page);
    const busy = "이미 분석 중이에요. 끝나면 다시 시도해 주세요.";
    api.answerPost({ status: 409, json: { error: busy } });
    api.answerGet(reading({ status: "running", stage: "레포 받기", progress: { done: 1, total: 4 } }));
    await start.click();
    await expect(block.getByRole("alert")).toHaveText(busy);
    await expect(block.getByRole("status")).toHaveText("레포 받기 (1/4)");
    expect(api.calls.get).toBe(first + 1);
    await expect(start).toBeDisabled();
    api.answerGet(reading({ status: "running", stage: "색인", progress: { done: 2, total: 4 } }));
    await page.clock.runFor(5000);
    await expect(block.getByRole("status")).toHaveText("색인 (2/4)");
    expect(api.calls.get).toBe(first + 2);
  });
```
- [ ] **Step 2: 실행, FAIL 확인.** `cd frontend && npx playwright test tests/lv-stat-analysis.spec.ts -g "analysis screen"`
  - 'a 500 counts…'와 'a lost connection…'은 `readAgain(3)`의 `expect.poll`이 시간을 넘긴다(지금은 첫 오류에 기다림이 끝남).
  - 'not JSON' 두 시험은 페이지 오류로 실패한다(`Cannot read properties of null (reading 'job')`).
  - '409…'는 상태 글이 `""`로 남아 실패한다.
  - 'while a job runs, a 500…'은 지금 동작을 고정하는 시험이라 처음부터 PASS다.
- [ ] **Step 3: 구현.** `received`:
  - ① 끊김(`null`): 기다리는 중(`stale > 0`)이면 `readError: offline`과 `stale: stale + 1`. 아니면 지금처럼.
  - ② 404·401: 지금처럼 바로 끝낸다.
  - ③ 200이 아니거나 `!isReading(body)`: `{...state, reads, signedIn: true, readError: status !== 200 ? errorText(body) : offline}`. 기다리는 중이면 `stale + 1`이고, 요청과 결과는 그대로 둔다.
  - ④ 맞는 200: 지금처럼.
  - `send`: 409면 `setSendError(errorText(reply.body))` 뒤에 `call()`을 한 번 바로 부르고 `setState((c) => received(c, r))`로 넣는다. 실패하면 `received(c, null)`이다.
  - 머리 설명, `extraReads` 위, `State`의 `readError`·`stale`, `received` 위 주석을 새 규칙으로 고친다. `route.ts` `POST`의 `rateLimit` 줄 위에 `// 「Claude 임시값」 회원마다 15분에 6번(store.ts rateLimit의 15분 창), 넘으면 429` 한 줄.
  - 문서(시험 없음) ① CONTRACT `## jobs/<jobId>.json`의 '읽는 차례' 줄에서 '그사이 GET이 200이 아닌 답을 주거나…' 문장을 바꾼다: "결과를 기다리는 동안(요청이 done인데 결과가 그 요청의 것이 아니어서 더 읽는 3번) GET이 401이면 로그인 안내, 404면 칸을 그리지 않고 기다림을 바로 끝낸다(요청과 결과를 비우고 더 읽지 않는다). 그 밖의 200이 아닌 답, 모양이 맞지 않는 200(JSON이 아님 등), 연결 끊김은 더 읽는 3번 중 하나로 세고 그 글(끊김·모양이 다름은 `연결을 확인해 주세요.`)을 보이며 계속 읽는다. 3번을 다 써도 결과가 오지 않으면 읽기를 멈추고, 마지막 답이 실패였으면 그 글을, 아니면 `분석 결과를 불러오지 못했어요.`를 보인다. 칸에 다른 기다림을 더하는 작업도 이 규칙(401·404만 끝냄)을 따른다. 분석을 요청했는데 409면 그 글을 보이고 곧바로 한 번 읽어 진행 중인 요청을 따라간다."
  - ② 끝에 `## 사용자에게 보이는 글`(Interfaces의 하위 절·꼴). 코드에서 글자 그대로 옮긴다: 분석 칸의 제목·안내·`로그인, 회원가입`·`분석 시작`·`다시 시도`·입력 예시·진행 꼴(`대기`, `<단계> (<done>/<total>)`)·요약 꼴·`판정 불가`·`모름 n개`·라벨 줄·`offline`·`resultLost`·`실패`; `analysis/route.ts`의 `signIn`·`urlHelp`·`limited`(「Claude 임시값」 회원마다 15분에 6번)·`switchedOff`와 403·500 글; `lv-stat.ts`의 409·503 글(503은 「Claude 임시값」 전체 대기 20건); 작업자 `error`: `worker.py` `MSG_*`, `analyze.py` `MSG_*`, `s2/ghapi.py` `RateLimited` 글; `repos.notes`: `analyze.py` `NOTE_*`와 f-string 메모 전부.
- [ ] **Step 4: 실행, PASS 확인.** `cd frontend && npx playwright test tests/lv-stat-analysis.spec.ts && npm run lint && npm run typecheck`. 모두 통과, lint·tsc 오류 없음.
- [ ] **Step 5: commit.** `git add frontend/components/analysis/github-lv-analysis.tsx frontend/app/api/lv-stat/analysis/route.ts frontend/tests/lv-stat-analysis.spec.ts lv-stat/service/CONTRACT.md && git commit -m "fix(frontend): 분석 칸이 결과를 기다리는 중 오류·끊김·JSON 아닌 답 한 번은 더 읽는 3번에 세고, 409면 곧바로 다시 읽음" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 2 (D2): 작업자 받기·찾기: 디스크 경고 줄에 받기 실패 수, 끊긴 clone은 시간 상한, 옛 이름 레포는 한 번만, 내 커밋 확인 오류는 넣고 계속

**Files:**
- Modify: `lv-stat/service/analyze.py`: 예외 정의(`UserError`·`DiskLow` 뒤에 `CloneTimedOut`), `_searched`, `discover`의 본인 소유 레포 내 커밋 확인, `clone`, `_clone_all`(받기 전 디스크 경고 줄)
- Modify: `lv-stat/service/CONTRACT.md`: `## 작업자 실행`의 '분석 한 건의 시간 상한' 줄과 '디스크 여유' 줄, `## 사용자에게 보이는 글`의 `### 레포 메모` 중 '시간 상한에 닿아 레포 {n}개는 받지 못함'(R19)
- Modify: `deploy/lv-stat/README.md`: '무엇이 어디서 도나'의 '디스크' 줄
- Test: `lv-stat/service/tests/test_analyze.py`: 고치는 시험 `test_clone_command_and_env`(timeout 갈래), `test_deadline_stops_cloning_with_note`, `test_disk_floor_stops_cloning_with_note`·`test_disk_estimate_is_github_size_or_big_repo_estimate`의 기대 글. 새 시험 5개.

**Interfaces:**
- Consumes: 1판 `analyze` 그대로다.
- Produces:
  - `class CloneTimedOut(Exception)`.
  - `clone(full_name, dest, big, timeout, run=None) -> bool`: 받으면 참, 실패하면 거짓. 시간을 넘기면 dest를 지우고 `CloneTimedOut`을 올린다. 디스크가 모자라면 지금처럼 `DiskLow`.
  - `_clone_all`은 `CloneTimedOut`이면 `시간 상한에 닿아 레포 n개는 받지 못함`(그 레포와 뒤의 레포 수)을 남기고 멈춘다. 받기 실패로 세지 않는다.
  - 받기 전 디스크 경고 줄: `디스크 여유가 모자라 레포 받기를 멈춤: 레포 %d개 중 %d개 받음, %d개는 받기 실패, %d개는 받지 않음(남은 공간 %d MiB, 다음 레포를 받으면 %d MiB < 남길 공간 %d MiB)`.
  - `_searched`는 정식 이름(`repos/{name}` 답의 `full_name`)이 검색 이름과 다르고 이미 찾은 이름이면 건너뛴다.
  - 「제안」 본인 소유 레포의 내 커밋 확인이 `G.GitHubError`면 그 레포를 넣는다(색인이 다시 묻고, 실패하면 `repos.failed`). `RateLimited`는 지금처럼 올린다.

- [ ] **Step 1: 실패하는 시험.**
  - 기대 글 두 곳(`test_disk_floor_stops_cloning_with_note`, `test_disk_estimate_is_github_size_or_big_repo_estimate`)에 `, 0개는 받기 실패`를 넣는다. 예: `"…레포 2개 중 1개 받음, 0개는 받기 실패, 1개는 받지 않음(남은 공간 2048 MiB, …)"`.
  - `test_clone_command_and_env`의 timeout 갈래: `with self.assertRaises(analyze.CloneTimedOut): analyze.clone("tester/demo", dest, True, 30, run=hang)` 뒤 `self.assertFalse(os.path.exists(dest))`. fail 갈래는 그대로 `assertFalse`.
  - `test_deadline_stops_cloning_with_note` 끝에 덧붙인다(1판 focus 1의 메모):
```python
        notes, home = [], tempfile.mkdtemp(dir=self.tmp)
        with self.assertRaises(analyze.UserError):
            analyze._clone_all([dict(full_name="tester/demo", default_branch="main", size=10, pushed_at=None, owned=True)],
                               home, time.time() - 1, Progress(), clone, notes)
        self.assertEqual(notes, ["시간 상한에 닿아 레포 1개는 받지 못함"])
```
  - 새 시험:
```python
    def test_disk_stop_log_counts_failed_clones(self):
        # 받기 전 점검이 멈출 때의 경고 한 줄: 받음 + 받기 실패 + 받지 않음 = 전체
        self.user()
        self.owned([repo_obj("tester/gone", "2026-03-03T00:00:00Z", size=10),
                    repo_obj("tester/new", "2026-03-02T00:00:00Z", size=10),
                    repo_obj("tester/old", "2026-03-01T00:00:00Z", size=50)])
        clone = LocalClone({"tester/new": self.make_src("new", PY_COMMITS),
                            "tester/old": self.make_src("old", GO_COMMITS)}, self.genv)   # tester/gone은 받지 못함
        job = new_job()
        with mock.patch.object(analyze, "_disk_free", lambda path: analyze.DISK_FLOOR + 10 * 1024), \
                self.assertLogs("analyze", "WARNING") as logs:
            p = self.run_analyze(job, clone)
        self.check_profile(p, job)
        self.assertEqual([f for f, _, _ in clone.calls], ["tester/gone", "tester/new"])
        self.assertEqual(p["repos"], {"found": 3, "analyzed": 1, "failed": 1,
                                      "notes": ["디스크 여유가 모자라 레포 1개는 받지 못함", "레포 1개는 받지 못함"]})
        stops = [r.getMessage() for r in logs.records if "디스크" in r.getMessage()]
        self.assertEqual(stops, ["디스크 여유가 모자라 레포 받기를 멈춤: 레포 3개 중 1개 받음, 1개는 받기 실패, 1개는 받지 않음"
                                 "(남은 공간 2048 MiB, 다음 레포를 받으면 2047 MiB < 남길 공간 2048 MiB)"])

    def test_clone_cut_by_the_clone_share_is_a_time_limit_note_not_a_failure(self):
        self.account(["tester/new", "tester/cut", "tester/later"])
        local, calls = LocalClone({"tester/new": self.make_src("new", PY_COMMITS)}, self.genv), []

        def clone_fn(full, dest, big, timeout):
            calls.append(full)
            if full == "tester/cut":
                raise analyze.CloneTimedOut(full)
            return local(full, dest, big, timeout)

        job = new_job()
        p = self.run_analyze(job, clone_fn)
        self.check_profile(p, job)
        self.assertEqual(calls, ["tester/new", "tester/cut"])
        self.assertEqual(p["repos"], {"found": 3, "analyzed": 1, "failed": 0, "notes": ["시간 상한에 닿아 레포 2개는 받지 못함"]})

    def test_search_result_renamed_to_a_known_repo_is_counted_once(self):
        # 커밋 검색이 옛 이름을 줄 수 있다. repos/{옛 이름}은 지금 이름의 정보를 준다. 이미 찾은 레포면 다시 넣지 않는다.
        self.user()
        app, lib = repo_obj("tester/app", "2026-03-01T00:00:00Z"), repo_obj("someone/lib", "2026-03-02T00:00:00Z")
        self.owned([app])
        items = [{"sha": "b" * 40, "repository": {"full_name": f, "fork": False, "private": False,
                                                    "owner": {"login": f.split("/")[0]}}}
                 for f in ("olduser/app", "someone/lib", "someone/old-lib")]
        self.api.routes[SEARCH] = (200, {"total_count": 3, "incomplete_results": False, "items": items}, {})
        self.api.routes["/repos/olduser/app"] = (200, app, {})
        self.api.routes["/repos/someone/lib"] = (200, lib, {})
        self.api.routes["/repos/someone/old-lib"] = (200, lib, {})
        _, repos = analyze.discover("tester", [])
        self.assertEqual([r["full_name"] for r in repos], ["someone/lib", "tester/app"])
        self.assertEqual({r["full_name"]: r["owned"] for r in repos}, {"someone/lib": False, "tester/app": True})

    def test_owned_commit_check_error_keeps_the_repo(self):
        # 「제안」 내 커밋 확인이 GitHub 오류(5xx를 3번 다시 해도 실패, 2차 한도 403)면 그 레포를 넣는다(색인이 다시 묻는다)
        for name, broken in (("5xx", (502, {"message": "Bad Gateway"}, {})),
                             ("secondary limit", (403, {"message": "You have exceeded a secondary rate limit."},
                                                  {"Retry-After": "60", "X-RateLimit-Remaining": "25"}))):
            with self.subTest(name), mock.patch.object(analyze.G, "_sleep", lambda s: None):
                self.api.routes.clear()
                self.user()
                good, flaky = repo_obj("tester/good", "2026-03-01T00:00:00Z"), repo_obj("tester/flaky", "2026-03-02T00:00:00Z")
                self.owned([good, flaky])
                self.api.routes[commit_check(flaky)] = broken
                _, repos = analyze.discover("tester", [])
                self.assertEqual([r["full_name"] for r in repos], ["tester/flaky", "tester/good"])

    def test_discover_rate_limit_is_raised(self):
        # 계정·본인 소유 목록·내 커밋 확인의 호출 한도는 그대로 올린다(작업자가 그 글로 요청을 닫음). 커밋 검색만 best-effort.
        app = repo_obj("tester/app", "2026-03-01T00:00:00Z")
        for name, target in (("user", "/users/tester"), ("owned list", OWNED), ("commit check", commit_check(app))):
            with self.subTest(name):
                self.api.routes.clear()
                self.user()
                self.owned([app])
                self.api.routes[target] = rate_limited()
                with self.assertRaisesRegex(analyze.G.RateLimited, RATE_MESSAGE):
                    analyze.discover("tester", [])
```
- [ ] **Step 2: 실행, FAIL 확인.** `python3 -m unittest discover -s lv-stat/service/tests -p 'test_analyze.py' -v`
  - 경고 글 시험 3개는 글이 달라 FAIL. `CloneTimedOut`을 쓰는 2개는 `AttributeError`로 ERROR. renamed 시험은 FAIL(`tester/app`·`someone/lib`가 두 번). commit check error 시험은 `GitHubError`로 ERROR. focus 1 덧붙임과 rate limit 시험은 지금 동작을 고정하므로 처음부터 PASS.
- [ ] **Step 3: 구현.**
  - `clone`: `rc is None`이면 `log.warning('레포 받기 멈춤(시간 상한) %s', full_name)`, dest를 지운 뒤 `raise CloneTimedOut(full_name)`.
  - `_clone_all`: `except CloneTimedOut:`에서 `notes.append(f'시간 상한에 닿아 레포 {total - i}개는 받지 못함')` 뒤 `break`. 경고 줄 인자는 `total, len(entries), failed, total - i, …`.
  - `_searched`: `info`를 받은 뒤 `canon = info['full_name'].lower()`. `canon != full.lower() and canon in names`면 건너뛰고, 아니면 `names.add(canon)`.
  - `discover`: 본인 소유 레포의 `G.get(…commits?author=…)`를 `try/except G.GitHubError`로 감싼다. 오류면 넣는다. 주석에 「제안」.
  - 문서: CONTRACT '분석 한 건의 시간 상한' 줄 끝에 "받기 몫이 다 되어 끊긴 레포는 받기 실패로 세지 않고 '시간 상한' 메모에 넣는다." '디스크 여유' 줄의 괄호를 "(레포 수(전체·받음·받기 실패·받지 않음), …)"로. README '디스크' 줄 괄호도 같게. `## 사용자에게 보이는 글`의 그 메모 줄 '언제'에 '받기 몫에서 끊긴 clone'을 더한다.
- [ ] **Step 4: 실행, PASS 확인.** `python3 -m unittest discover -s lv-stat/service/tests -v && $(uv python find 3.10) -m unittest discover -s lv-stat/service/tests -v`. 둘 다 OK.
- [ ] **Step 5: commit.** `git add lv-stat/service/analyze.py lv-stat/service/tests/test_analyze.py lv-stat/service/CONTRACT.md deploy/lv-stat/README.md && git commit -m "fix(lv-stat): 디스크 경고 줄에 받기 실패 수, 받기 몫에서 끊긴 레포는 시간 상한, 옛 이름 레포는 한 번만, 내 커밋 확인 오류는 넣고 계속" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 3 (D3): 배포 스크립트: 비밀 셸 변수를 내보내지 않음, 데이터 폴더 0700, 실패한 판은 자리를 차지하지 않음, 작업자 자신의 OOM을 적음

**Files:**
- Modify: `deploy/lv-stat/deploy_worker.sh`: 토큰 단락('토큰은 셸 변수로만' 주석 아래), '# 1) 새 판'의 `mkdir -p "$base/releases" "$lvdata"`, '# 2) 자체 점검' 실패 갈래, 유닛 글(`want=`)의 `OOMPolicy=continue` 위 주석, `rollback()`, '# 5) 판 정리'
- Modify: `deploy/lv-stat/README.md`('무엇이 어디서 도나'의 '코드'·'데이터'·'메모리 한도의 까닭' 줄), `lv-stat/service/CONTRACT.md`(`## 폴더`의 '요청·결과 파일은 소유자만 읽고 쓴다' 줄, `## 작업자 실행`의 '메모리' 줄)
- Test: `deploy/lv-stat/tests/test_deploy_worker.py`: `run_script`에 `shell_env=None`, 새 시험 4개

**Interfaces:**
- Consumes: 1판 배포 스크립트.
- Produces:
  - 비밀을 담는 셸 변수(`token`)는 처음 쓰기 전에 `unset`한다. 부르는 쪽이 같은 이름을 export했어도 자식에게 가지 않는다(D6이 이름 목록을 넓힌다).
  - `<CAREER_DATA_DIR>/lv-stat`은 배포마다 0700이다.
  - `.ready` = 다 복사했고 배포에 실패하지 않은 판. 자체 점검 실패·되돌린 판(지금 도는 판이 아니면)은 `.ready`를 지운다. 다음 성공한 배포가 `.ready` 없는 판 폴더를 지운다(지금 판·바로 전 판 제외). 같은 커밋을 다시 배포하면 새로 복사한다.
  - 시험 도우미 `run_script(commit, src=None, token=None, shell_env=None, **extra)`(D6이 `key`·`llm`을 더한다).

- [ ] **Step 1: 실패하는 시험.**
```python
    def test_secret_shell_variable_is_not_exported_even_if_the_caller_exported_one_by_that_name(self):
        r = self.run_script(sha(1), token=TOKEN, shell_env={'token': 'inherited-not-a-secret'})
        self.assertEqual(r.returncode, 0, r.stderr)                     # 자식 환경 검사는 run_script 가 한다
        self.assertEqual(self.envfile.read_text(), f'LV_GITHUB_TOKEN={TOKEN}\n')   # D6이 env_text(…)로 바꾼다

    def test_data_folder_is_owner_only(self):
        lvdata = self.home / 'career-data-staging' / 'lv-stat'
        self.assertEqual(self.run_script(sha(1)).returncode, 0)
        self.assertEqual(stat.S_IMODE(lvdata.stat().st_mode), 0o700)
        lvdata.chmod(0o755)                                             # 1판 배포가 러너의 umask 로 만든 폴더
        self.assertEqual(self.run_script(sha(2)).returncode, 0)
        self.assertEqual(stat.S_IMODE(lvdata.stat().st_mode), 0o700)

    def test_failed_release_does_not_take_a_slot(self):
        t0 = time.time() - 10_000
        for n in range(1, 6):
            self.assertEqual(self.run_script(sha(n)).returncode, 0)
            os.utime(self.base / 'releases' / sha(n) / '.ready', (t0 + n, t0 + n))
        self.set_active(False)
        self.assertEqual(self.run_script(sha(6)).returncode, 1)
        self.assertFalse((self.base / 'releases' / sha(6) / '.ready').exists())
        self.set_active(True)
        self.assertEqual(self.run_script(sha(7)).returncode, 0)
        self.assertEqual(self.releases(), [sha(n) for n in (2, 3, 4, 5, 7)])
        self.assertEqual(self.current(), sha(7))

    def test_self_check_failure_does_not_take_a_slot_and_the_commit_is_copied_again(self):
        self.assertEqual(self.run_script(sha(1)).returncode, 0)
        bad = self.make_source(Path(self.temp.name).resolve() / 'bad', fail=True)
        self.assertEqual(self.run_script(sha(2), src=bad).returncode, 1)
        self.assertFalse((self.base / 'releases' / sha(2) / '.ready').exists())
        self.assertEqual(self.run_script(sha(2)).returncode, 0)           # 같은 커밋을 다시: 새로 복사한다
        self.assertFalse((self.base / 'releases' / sha(2) / 'service' / 'FAIL_SELF_CHECK').exists())
        self.assertEqual(self.current(), sha(2))
        self.assertEqual(self.releases(), [sha(1), sha(2)])
```
  `run_script`: `shell_env`가 있으면 그 이름·값을 자식 환경에 더한다(`token=`은 이미 인자 이름이라 따로 둔다).
- [ ] **Step 2: 실행, FAIL 확인.** `bash -n deploy/lv-stat/deploy_worker.sh && PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s deploy/lv-stat/tests -v`
  - export 시험: `토큰 값이 외부 명령의 환경에 나옴`으로 FAIL. 데이터 폴더: 0o755 ≠ 0o700. 실패한 판: releases가 `[3,4,5,6,7]`. 자체 점검: 두 번째 배포가 1로 끝남(복사하지 않아 FAIL_SELF_CHECK가 남음).
- [ ] **Step 3: 구현.**
  - 토큰 단락의 `token=${LV_GITHUB_TOKEN:-}` 앞에 `unset token`(주석: 부르는 쪽이 같은 이름을 export했어도 값이 자식 환경에 가지 않게).
  - '1) 새 판'의 `mkdir -p` 뒤에 `chmod 700 "$lvdata"`.
  - 자체 점검 실패 갈래의 `exit 1` 앞에 `[ "$(readlink -f "$base/current" 2>/dev/null || true)" = "$rel" ] || rm -f "$rel/.ready"`.
  - `rollback()` 첫머리에 `[ "$rel" = "$prev_rel" ] || rm -f "$rel/.ready"`.
  - '5) 판 정리' 루프 뒤에 `.ready`가 없는 `releases/*` 폴더를 지운다(`readlink -f`가 `$rel`·`$prev_rel`이면 건너뜀).
  - `OOMPolicy=continue` 위 주석에 더한다: 커널은 한도를 넘긴 묶음에서 메모리를 가장 많이 쓰는 프로세스를 고르므로 작업자 자신이 죽을 수 있다. 그러면 Restart=on-failure로 다시 켜지고 하던 요청은 그때 닫힌다.
  - 문서(시험 없음): README '코드' 줄에 "실패한 판(자체 점검 실패·되돌림)은 표시를 지워 5판 자리를 차지하지 않고 다음 성공한 배포가 지운다. 같은 커밋을 다시 배포하면 새로 복사한다." '데이터' 줄을 `(jobs·profiles·work, 0700)`로. README '메모리 한도의 까닭' 줄 끝과 CONTRACT '메모리' 줄 끝에 "다만 커널은 한도를 넘긴 묶음에서 메모리를 가장 많이 쓰는 프로세스를 고르므로 작업자 자신이 죽을 수도 있다. 그러면 systemd가 10초 뒤 다시 켜고(`Restart=on-failure`, 상태 `Result=oom-kill`), 하던 요청은 다시 켤 때 `작업자가 다시 시작되어 중단됐습니다. 다시 요청해 주세요.`로 닫힌다." CONTRACT `## 폴더`의 그 줄을 "`lv-stat/`와 그 안의 `jobs/`·`profiles/`·`work/`는 0700이다(웹은 mode 0700으로, 작업자는 systemd `UMask=0077`로 만들고, 배포 스크립트가 `lv-stat/`를 배포마다 0700으로 맞춘다)"로.
- [ ] **Step 4: 실행, PASS 확인.** 같은 명령을 3.12와 `$(uv python find 3.10)`으로. 기존 시험 포함 모두 OK.
- [ ] **Step 5: commit.** `git add deploy/lv-stat/deploy_worker.sh deploy/lv-stat/tests/test_deploy_worker.py deploy/lv-stat/README.md lv-stat/service/CONTRACT.md && git commit -m "fix(deploy): 비밀 셸 변수를 내보내지 않고, 데이터 폴더를 0700으로, 실패한 판은 판 자리를 차지하지 않게, 작업자 자신의 OOM을 적음" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 4 (D4): CD: 작업자는 lv-stat/service·배포 파일이 바뀔 때만 다시 켬

**Files:**
- Modify: `.github/workflows/cd.yml`: `changes` 잡의 `id: diff` 단계(`# 손으로 돌렸거나 비교할 커밋이 없으면 모두 배포` 주석 아래 `files=$(printf …)` 목록, `# LV 분석 작업자…` 주석 아래 `lv_worker` 패턴)
- Modify: `.github/workflows/ci.yml`: 머리 설명의 `lv-stat/·deploy/lv-stat/·…` 줄, `changes` 잡 `id: diff` 단계의 `lv_stat` 패턴과 그 위 주석
- Modify: `deploy/lv-stat/README.md`: '무엇이 어디서 도나'의 '언제' 줄
- Create: `deploy/lv-stat/tests/test_workflow_wiring.py`

**Interfaces:**
- Produces:
  - 작업자 경로 필터: `^(lv-stat/service/|deploy/lv-stat/|\.github/workflows/cd\.yml)`.
  - 모두 배포 목록(비교할 커밋이 없을 때 쓰는 1판 갈래, 갈래 조건은 그대로): `printf 'job-skill/\nbackend/\nfrontend/\nlv-stat/service/\n'`. 그래서 그 갈래에서도 작업자가 배포된다.
  - CD에 손 실행 입력을 더하지 않는다(R28). 1판의 `workflow_dispatch: {}` 줄은 그대로 둔다.
  - CI `lv_stat`은 `ci.yml`과 `cd.yml` 둘 다에 돈다.
  - 시험 파일과 도우미(D5·D6·D7이 이 파일에 시험을 더함): `diff_step(text) -> str`, `outputs(step) -> dict[str, list[str]]`, `fallback(step) -> list[str]`, `runs(patterns, files) -> bool`, `WorkflowWiringTest.setUp`의 `self.cd`.

- [ ] **Step 1: 실패하는 시험**(새 파일, 표준 라이브러리만, Actions를 돌리지 않고 글로 본다).
```python
"""CD·CI 워크플로 글 시험: LV 작업자 배포·시험이 언제 도는지 글로 본다(test_web_lv_switch.py 와 같은 방식)."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[3]
CD, CI = ROOT / '.github/workflows/cd.yml', ROOT / '.github/workflows/ci.yml'


def diff_step(text):
    start = text.index('- id: diff')
    return text[start:text.index('\n\n', start)]


def outputs(step):
    """출력 이름 → 그 출력을 참으로 만드는 grep -qE '…' 패턴들(echo "<이름>=$v" 앞에 나온 것)."""
    found, pending = {}, []
    for line in step.splitlines():
        pending += re.findall(r"grep -qE '([^']+)'", line)
        m = re.search(r'echo "(\w+)=\$v"', line)
        if m:
            found[m.group(1)], pending = pending, []
    return found


def fallback(step):
    """비교할 커밋이 없을 때 쓰는 '모두 배포' 경로 목록(1판 갈래)."""
    return re.search(r"files=\$\(printf '([^']*)'\)", step).group(1).split('\\n')


def runs(patterns, files):
    return any(re.search(p, f) for p in patterns for f in files if f)


class WorkflowWiringTest(unittest.TestCase):
    def setUp(self):
        self.cd = CD.read_text(encoding='utf-8')
        self.step = diff_step(self.cd)
        self.out = outputs(self.step)

    def test_worker_redeploys_only_for_its_code_its_deploy_script_or_cd(self):
        lv = self.out['lv_worker']
        for path in ('lv-stat/service/worker.py', 'lv-stat/service/defs/techs.json', 'lv-stat/service/requirements-llm.lock',
                     'lv-stat/service/CONTRACT.md',          # R29: 문서만 바꾼 커밋으로도 새 작업자 배포를 부를 수 있다
                     'deploy/lv-stat/deploy_worker.sh', '.github/workflows/cd.yml'):
            self.assertTrue(runs(lv, [path]), path)
        for path in ('lv-stat/CLAUDE.md', 'lv-stat/docs/superpowers/plans/x.md', 'lv-stat/pipeline/extract.py',
                     'frontend/app/page.tsx', 'deploy/web/deploy.sh'):
            self.assertFalse(runs(lv, [path]), path)
        line = re.search(r'\n(\s*if [^\n]*)\n\s*echo "lv_worker=\$v"', self.step).group(1)
        self.assertIn('[ "$GITHUB_REF_NAME" = develop ]', line)

    def test_the_deploy_everything_list_still_deploys_every_part(self):
        every = fallback(self.step)
        for name in ('job_skill', 'web', 'staging_backend', 'lv_worker'):
            self.assertTrue(runs(self.out[name], every), name)

    def test_lv_stat_ci_runs_when_either_workflow_changes(self):
        lv = outputs(diff_step(CI.read_text(encoding='utf-8')))['lv_stat']
        for path in ('.github/workflows/cd.yml', '.github/workflows/ci.yml', 'deploy/lv-stat/tests/test_workflow_wiring.py',
                     'lv-stat/service/worker.py', 'deploy/web/deploy.sh'):
            self.assertTrue(runs(lv, [path]), path)


if __name__ == '__main__':
    unittest.main()
```
- [ ] **Step 2: 실행, FAIL 확인.** `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s deploy/lv-stat/tests -p 'test_workflow_wiring.py' -v`. 경로 필터: `lv-stat/CLAUDE.md`가 맞아 FAIL. ci: `cd.yml`이 맞지 않아 FAIL. 모두 배포 목록 시험은 지금 동작을 고정하므로 처음부터 PASS다(패턴만 바꾸고 목록의 `lv-stat/`을 그대로 두면 FAIL이 된다).
- [ ] **Step 3: 구현.**
  - cd.yml diff 단계의 모두 배포 목록에서 `lv-stat/`를 `lv-stat/service/`로(갈래 조건과 다른 경로는 그대로).
  - `lv_worker` 패턴을 `'^(lv-stat/service/|deploy/lv-stat/|\.github/workflows/cd\.yml)'`로.
  - ci.yml `lv_stat` 패턴을 `'^(lv-stat/|deploy/lv-stat/|deploy/web/deploy\.sh|\.github/workflows/(ci|cd)\.yml)'`로, 머리 설명과 패턴 위 주석에 cd.yml을 더한다.
  - README '언제' 줄: `lv-stat/`을 `lv-stat/service/`로 바꾸고 "문서(`lv-stat/docs/`·`CLAUDE.md` 등)만 바뀌면 작업자를 다시 켜지 않는다(하던 분석이 끊기지 않게)."를 더한다.
- [ ] **Step 4: 실행, PASS 확인.** `bash -n deploy/lv-stat/deploy_worker.sh && PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s deploy/lv-stat/tests -v`(3.10도). 모두 OK.
- [ ] **Step 5: commit.** `git add .github/workflows/cd.yml .github/workflows/ci.yml deploy/lv-stat/tests/test_workflow_wiring.py deploy/lv-stat/README.md && git commit -m "fix(deploy): 작업자는 lv-stat/service·배포 파일이 바뀔 때만 다시 켬" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


---

## 파트 A — 공고 줄 분류기 (Python, `lv-stat/service/`)

공통 규칙(이 파트의 모든 작업):
- 시험 명령은 `python3 -m unittest discover -s lv-stat/service/tests -p '<파일>' -v`이다. 통과하면 같은 명령을 Python 3.10으로 한 번 더 돌린다: `$(uv python find 3.10) -m unittest discover -s lv-stat/service/tests -p '<파일>' -v`. `discover -s`라야 tests 폴더가 `sys.path`에 들어가 `test_worker.py`의 `from test_analyze import …`가 된다.
- 시험 파일은 1판처럼 `HERE = os.path.dirname(os.path.abspath(__file__))`, `SERVICE = os.path.realpath(os.path.join(HERE, '..'))`를 두고 `sys.path.insert(0, SERVICE)`로 모듈을 불러온다. `REPO = os.path.realpath(os.path.join(SERVICE, '..', '..'))`이다.
- 시험의 줄 글은 모두 지어낸 것이다. 공고 글은 파일·로그·시험·커밋에 넣지 않는다. 로그에는 수·공고 번호·예외 종류만 남긴다.
- `anthropic`은 `llm.py`만, 그것도 `open_llm` 안에서 늦게 불러온다. 다른 모듈과 시험은 맨 위에서 부르지 않는다. 시험은 가짜 client만 쓰고 네트워크를 부르지 않는다. 진짜 SDK가 있어야 하는 시험은 `tests/test_llm_*.py`(A11)에만 둔다. 그 밖의 시험 파일 이름은 `test_llm`으로 시작하지 않는다(D7이 그 이름으로 SDK 시험을 고른다).
- 시험과 문서의 특수 글자(공백 종류·폭 없는 글자)는 `\U00003000`(Python)·`\u{3000}`(JS)처럼 이스케이프로 쓴다. U+00A0·U+1680·U+2000–U+200B·U+2028·U+2029·U+202F·U+205F·U+3000·U+FEFF는 계획 글·코드 블록·소스 어디에도 날 글자로 넣지 않는다(Python은 `\xHH`(0x100 아래)·`\U0000XXXX`·`\N{…}`, JS·TS는 `\u{…}`(정규식 리터럴은 u 깃발)·`\xHH`. `\u` 뒤에 16진수 네 자리를 붙인 꼴은 도구 호출 글에서 날 글자로 풀리므로 계획·소스·시험 어디에도 쓰지 않는다. 제어 글자는 `\x85`·`\x1f`). 합친 계획은 컨트롤러가 그 글자를 훑어 막는다.
- 날 글자 검사: 이런 이스케이프를 쓰는 작업(A2의 `lines.py`·`tests/test_lines.py`, A9의 `CONTRACT.md` lineKey 표)은 확인 단계에서 쓴 파일을 아래 명령으로 훑는다. 결과는 `[]`이어야 한다(날 글자가 있으면 파일과 줄 번호가 나온다).
  `python3 -I -c "import sys; bad = {chr(c) for c in (0xa0, 0x1680, *range(0x2000, 0x200c), 0x2028, 0x2029, 0x202f, 0x205f, 0x3000, 0xfeff)}; print([(p, i) for p in sys.argv[1:] for i, l in enumerate(open(p, encoding='utf-8').read().split(chr(10)), 1) if bad & set(l)])" <파일…>`
- 카테고리 목록은 어디서나 `CODES` 차례(L O B E D F A)로 쓴다.
- 앞 작업이 고친 파일(`CONTRACT.md`·`worker.py`·`tests/test_worker.py`)은 줄 번호가 아니라 절 제목·함수 이름으로 위치를 잡는다.
- 커밋 메시지의 끝줄은 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`이다.

---


### Task 5 (A1): 정의 파일 읽기 (`defs.py`)

**Files:**
- Create: `lv-stat/service/defs.py`
- Test: `lv-stat/service/tests/test_defs.py`. 합성 정의만 쓴다. 진짜 `defs/techs.json`은 Task A3·A4에서 시험한다.

**Interfaces:**
- Consumes: C1.
- Produces (`defs.py`, 표준 라이브러리만):
  - `CODES = ('L', 'O', 'B', 'E', 'D', 'F', 'A')`
  - `BRANCHES = ('async', 'realtime', 'batch', 'external', 'dataplatform', 'mobile', 'ml', 'llm', 'finetune_serving', 'mlops', 'vision')`
  - `RELATIONS = ('example', 'choose', 'all', 'none')`
  - `DEFAULT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'defs', 'techs.json')`. `defs/` 폴더에는 `__init__.py`를 두지 않는다. 두면 `import defs`가 이 모듈 대신 그 폴더를 집는다.
  - `class DefsError(ValueError)`
  - `norm(s: str) -> str`: NFC로 바꾸고, 공백 묶음을 한 칸으로 줄이고, 앞뒤 공백을 지운 뒤 `casefold()` 한다.
  - `is_case_sensitive(phrase: str, explicit=()) -> bool`: `phrase in explicit`이면 참이다. 또는 `len(phrase) <= 2`이고 ASCII 글자가 하나 이상 있으면 참이다(`C`·`R`·`Go`·`JS`·`C#`·`MQ`·`DW`·`DB`·`k6`).
  - `validate(data: dict) -> list[str]`: 문제 글의 목록이다. 비어 있으면 맞는 파일이다.
  - `load(path: str | None = None) -> Defs`: path가 None이면 부를 때의 `DEFAULT_PATH`를 쓴다(시험이 바꿀 수 있게). 파일이 없거나, JSON이 깨졌거나, `validate`가 문제를 내면 `DefsError('정의 파일이 맞지 않습니다: ' + 첫 문제)`를 낸다.
  - `class Defs`
    - 속성: `dict_version: str`, `source: dict`(없으면 `{}`), `techs: dict[str, dict]`(정규 이름 → 줄), `kinds: dict[str, dict]`, `branch_rows: list[dict]`(파일 차례), `capabilities: dict[str, dict]`(파일 차례), `exclusions: dict[str, list[str]]`.
    - `canonical(name) -> str | None`: 정규 이름이나 별칭을 `norm`으로 찾는다. `noScan` 글도 찾는다. 빈 글이면 None이다.
    - `categories_of(names) -> set[str]`
    - `branch_default(name) -> dict`: 그 갈래의 첫 줄이다.
    - `branch_row(name, category) -> dict | None`
    - `detectable_names(code) -> list[str]`: `detectable`이 참이고 `code`가 categories에 있는 이름을 정렬해 돌려준다.
    - `languages() -> list[str]`: kind가 `language`인 이름을 정렬해 돌려준다.
    - `phrases() -> list[tuple[str, bool, tuple]]`: (글, 대소문자 구분, 효과)의 목록이다.
    - 다른 영역(B)은 `Defs`만 쓴다: `.techs`, `.kinds`, `.canonical()`, `.detectable_names()`, `.languages()`, `.dict_version`.
  - `phrases()`의 효과:

    | 출처 | 효과 |
    |---|---|
    | 기술 이름·별칭(`noScan` 빼고) | `('name', 정규 이름)` |
    | `kinds[].words` | `('kind', 종류)` |
    | `branches[].words` | `('branch', 갈래, 카테고리)` |
    | `capabilities[].words` | `('cap', 능력)` |
    | `exclusions.qsh_words` | `('qsh',)` |
    | `exclusions.none_words` | `('none',)` |
    | `exclusions.conflict_words` | `('conflict',)` |

    대소문자 구분 칸은 `is_case_sensitive(글, 그 기술의 caseSensitive)`이다.
- 검사 13가지(`validate`). 문제 글에는 괄호 안의 낱말이 들어간다.
  1. `dictVersion`이 `^\d{4}-\d{2}-\d{2}\.\d+$`에 맞는다 (`dictVersion`).
  2. 기술 이름이 겹치지 않고, 칸이 `name aliases kind categories detect detectable qsh noScan caseSensitive`이다 (`techs[이름]`).
  3. categories가 CODES 안에 있고 겹치지 않는다 (`.categories`).
  4. kind가 kinds 안에 있다 (`.kind`).
  5. detect의 칸이 `deps imports files configs`이고 모두 빈 글 없는 목록이다. deps는 `npm:`·`pypi:`·`maven:`·`pub:`·`go:`, imports는 `java:`·`py:`·`js:`·`pub:`·`go:`로 시작하고 접두어 뒤가 비지 않는다. `maven:` 뒤는 `<group>:<artifact>` 또는 `<group>:*`이다. `pypi:` 뒤는 PEP 503 꼴(`re.sub(r'[-_.]+', '-', x).lower() == x`)이다. files는 `/`로 시작하지 않는다. configs는 소문자다(줄을 소문자로 바꿔 맞추므로) (`.detect`).
  6. `detectable`이면 categories가 비어 있지 않고 kind가 `ai_tool`이 아니다 (`.detectable`).
  7. kinds의 이름이 겹치지 않고, categories가 CODES 안에 있고, `members`가 그 kind를 가진 기술 이름의 정렬과 같다 (`kinds[이름]`).
  8. 갈래 줄의 (name, category)가 겹치지 않고, 이름 모음이 BRANCHES와 같고, words·evidence가 있다 (`branches`).
  9. 능력의 이름이 겹치지 않는다. categories·apply가 CODES 안에 있다. branch는 BRANCHES 안이나 None, kind는 kinds 안이나 None이다. `when[]`은 `{words: 빈 목록이 아님, apply, qsh: bool, ask: bool}`이다 (`capabilities[이름]`).
  10. `exclusions`에 `qsh_words`·`none_words`·`conflict_words`(빈 글 없는 목록)가 있다 (`exclusions`).
  11. `noScan`·`caseSensitive`가 그 기술의 이름·별칭 안에 있다 (`.noScan`·`.caseSensitive`).
  12. 서로 다른 두 기술의 이름·별칭이 같은 `norm`을 갖지 않는다 (`이름 겹침`).
  13. 서로 다른 주인의 말이 같은 `norm`을 갖지 않는다. 첫째 훑기의 말(기술·종류·갈래·뺄 말) 사이, 능력 말 사이, 능력 말과 첫째 훑기의 말 사이를 모두 본다. 대소문자를 가리는 짧은 말은 글 그대로 비교한다 (`말 겹침`).

- [ ] **Step 1: 실패하는 시험 쓰기.** 시험 파일의 `minimal()`이 합성 정의를 돌려준다. `tech(m, 이름)`은 그 기술 줄이다.
  - 기술 5개: Java(language, L, detectable), Go(별칭 Golang, language, L, detectable), Spring Boot(별칭 SpringBoot·스프링 부트, backend_framework, B, imports `java:org.springframework.boot`, detectable), MySQL(rdbms, D, configs `jdbc:mysql:`), Cursor(ai_tool, A, caseSensitive `['Cursor']`).
  - 종류: language[L], backend_framework[B] 말 `백엔드 프레임워크`, rdbms[D] 말 `RDBMS`, ai_tool[A] 말 `AI 코딩 도구`, other[].
  - 갈래 12줄: async/B `비동기`, realtime/B `실시간 통신`, batch/B `배치 작업`, external/B `외부 API`, external/F `지도 API`, dataplatform/E `데이터 레이크`, mobile/F `모바일 앱`, ml/A `머신러닝`, llm/A `LLM`, finetune_serving/A `파인튜닝`, mlops/A `MLOps`, vision/A `컴퓨터 비전`.
  - 능력: `백엔드 개발`([B], 말 `백엔드 개발`), `보안·인증`([B], when `[{'words': ['시큐어 코딩'], 'apply': [], 'qsh': True, 'ask': False}]`).
  - 뺄 말: qsh `TDD`, none `경력`, conflict `자격증`.
  ```python
  def test_minimal_is_valid(self):
      self.assertEqual(defs.validate(minimal()), [])
      d = defs.load(self.write(minimal()))
      self.assertEqual(d.dict_version, '2026-11-28.1')
  def test_load_default_path(self):   # load()와 load(None)은 부를 때의 DEFAULT_PATH를 읽는다
      with mock.patch.object(defs, 'DEFAULT_PATH', self.write(minimal())):
          self.assertEqual((defs.load().dict_version, defs.load(None).dict_version), ('2026-11-28.1', '2026-11-28.1'))
  def test_canonical(self):
      for s in ('spring  boot', '스프링 부트', 'SpringBoot', 'Spring Boot'):
          self.assertEqual(self.d.canonical(s), 'Spring Boot')
      self.assertIsNone(self.d.canonical('Nope')); self.assertIsNone(self.d.canonical(''))
  def test_detectable_names(self):
      self.assertEqual(self.d.detectable_names('B'), ['Spring Boot'])
      self.assertEqual(self.d.detectable_names('L'), ['Go', 'Java'])
      self.assertEqual(self.d.detectable_names('A'), [])
  def test_branch_rows(self):
      self.assertEqual(self.d.branch_default('external')['category'], 'B')
      self.assertEqual(self.d.branch_row('external', 'F')['words'], ['지도 API'])
  def test_phrases(self):
      p = set(self.d.phrases())
      for row in [('Java', False, ('name', 'Java')), ('Go', True, ('name', 'Go')), ('Golang', False, ('name', 'Go')),
                  ('Cursor', True, ('name', 'Cursor')), ('RDBMS', False, ('kind', 'rdbms')),
                  ('비동기', False, ('branch', 'async', 'B')), ('백엔드 개발', False, ('cap', '백엔드 개발')),
                  ('TDD', False, ('qsh',)), ('경력', False, ('none',)), ('자격증', False, ('conflict',))]:
          self.assertIn(row, p)
  def test_detect_prefixes(self):   # C1 detect 꼴: 접두어 일곱 가지와 끝 '/'·'*' 접두사 표시를 받는다
      m = minimal()
      tech(m, 'MySQL')['detect'] = {
          'deps': ['npm:mysql2', 'npm:@x/', 'pypi:mysql-connector-python', 'maven:com.mysql:mysql-connector-j', 'maven:com.mysql:*',
                   'pub:mysql1', 'go:github.com/go-sql-driver/mysql'],
          'imports': ['java:com.mysql', 'py:pymysql', 'js:mysql2', 'js:mysql-*', 'pub:mysql1', 'go:github.com/go-sql-driver/mysql'],
          'files': ['**/my.cnf'], 'configs': ['jdbc:mysql:']}
      self.assertEqual(defs.validate(m), [])
  def test_each_rule_rejects(self):   # 검사마다 subTest 하나: (minimal을 고치는 함수, 문제 글에 든 낱말)
      ...  # dictVersion '2026-11-28' / Java 두 번 / categories ['Q'] / kind 'nope' /
           # 검사 5: imports ['foo:x'], deps ['java:x'], deps ['maven:com.mysql'], deps ['pypi:Py_JWT'], files ['/Dockerfile'], configs ['JDBC:mysql:'] /
           # MySQL detectable True + categories [] / Cursor detectable True / rdbms members [] / vision 줄 뺌 /
           # 능력 branch 'nope' / exclusions에서 conflict_words 뺌 / noScan ['X'] / Go 별칭 'java' / 갈래 말 'TDD'
      # 각 경우 self.assertTrue(any(word in msg for msg in defs.validate(broken)))와 load가 DefsError
  def test_load_missing_or_broken_file(self):   # 없는 경로·'{' 글 → DefsError
  ```
- [ ] **Step 2: 돌려서 실패 확인.** `python3 -m unittest discover -s lv-stat/service/tests -p 'test_defs.py' -v` → FAIL(`ModuleNotFoundError: No module named 'defs'`).
- [ ] **Step 3: 구현.** 위 시그니처대로 쓴다. `Defs`는 읽을 때 `norm` 찾기표(이름·별칭 → 정규 이름)와 `phrases()` 목록을 한 번 만든다.
- [ ] **Step 4: 돌려서 통과 확인.** 같은 명령 → `OK`. 3.10으로도 `OK`.
- [ ] **Step 5: 커밋.**
  ```
  git add lv-stat/service/defs.py lv-stat/service/tests/test_defs.py
  git commit -F - <<'EOF'
  feat(lv-stat): 정의 파일 읽기(defs.py)

  Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
  EOF
  ```

---


### Task 6 (A2): 줄 키·줄 기록·공고 색인 파일 (`lines.py`)

**Files:**
- Create: `lv-stat/service/lines.py`
- Test: `lv-stat/service/tests/test_lines.py`

**Interfaces:**
- Consumes: A1 `CODES`, `BRANCHES`, `RELATIONS`.
- Produces(B11이 `make_record`·`LineStore.write`로 합성 기록을 쓴다):
  - 상수: `SCHEMA_LINE = 'lv-stat-line/1'`, `SCHEMA_INDEX = 'lv-stat-postings/1'`, `SCHEMA_REPORT = 'lv-stat-report/1'`, `STATUSES = ('mapped', 'excluded', 'undecided', 'failed')`, `SOURCES = ('team', 'rule', 'llm')`, `UNAVAILABLE = ('llm_off', 'no_key', 'no_sdk', 'cap_reached', 'key_rejected')`, `FAILED = ('api_error', 'bad_output', 'refusal')`, `CAUSES = UNAVAILABLE + FAILED`.
  - `WS = re.compile('[\t\n\x0b\x0c\r \x85\xa0\U00001680\U00002000-\U0000200a\U00002028\U00002029\U0000202f\U0000205f\U00003000]+')`: Unicode White_Space 25자다. 소스에도 이 이스케이프 그대로 쓴다(날 글자 금지). `TRIM = ''.join(chr(c) for c in range(0x21))`.
  - `normalize(text) -> str`: `WS.sub(' ', unicodedata.normalize('NFC', text)).strip(TRIM)`. 백엔드 `SkillCategoryService.fingerprint`(NFC → `\s`+UNICODE_CHARACTER_CLASS 묶음을 한 칸 → `trim()`)와 같은 글이 된다.
  - `line_key(text) -> str | None`: normalize한 글의 UTF-8 SHA-256(16진수 64자)이다. 빈 글이면 None이다.
  - `now_iso() -> str`: `'YYYY-MM-DDTHH:MM:SSZ'`(UTC).
  - `make_record(key, fields, map_version, mapped_at, cause=None, attempts=0) -> dict`: fields의 칸은 `status reason categories names kinds branches aiTool source`이다.
  - `record_problems(rec, key=None) -> list[str]`:
    - 칸 모음이 정확히 `schema lineKey mapVersion status reason categories names kinds branches aiTool source cause attempts mappedAt`이어야 한다. 다른 칸(줄 글 등)이 있으면 문제다.
    - 값: reason은 status가 excluded일 때만 `qsh`·`none`이고 그 밖에는 None이다. category·relation·branch·source·cause는 정한 값 안이다. `attempts`는 0 이상의 정수다(bool은 안 됨).
    - 일관성: `mapped`가 아니면 categories·names·kinds·branches는 []이고 aiTool은 거짓이다. `failed`면 cause가 FAILED 안이다. `undecided`면 cause가 UNAVAILABLE 안이다. source가 `llm`이면 cause는 None이다. `failed`이거나 cause가 FAILED이거나 source가 `llm`이면 attempts는 1 이상이다(LLM에 보낸 줄이다).
  - `attempts`의 뜻(R28): 이 mapVersion에서 이 줄을 LLM에 보낸 실행 수다. 세는 규칙은 A9가 정한다.
  - `write_json(path, data)`: 1판 `worker.write_json`과 같은 방식이다(같은 폴더의 임시 파일 → fsync → `os.replace`). 파일은 0600이다.
  - `class LineStore(data_dir)`
    - `.dir = <data_dir>/lines`(0700, 만든 뒤 `chmod`), `.spend_path = <data_dir>/llm-spend.json`, `.lock_path = <data_dir>/.mapping.lock`
    - `read(key) -> dict | None`: 깨졌거나, lineKey가 다르거나, `record_problems`가 있으면 None이다(그 줄은 다시 분류된다). key가 16진수 64자가 아니면 ValueError다.
    - `write(record)`: `record_problems`가 있으면 ValueError를 내고 아무것도 쓰지 않는다.
    - `read_index() -> dict[str, dict]`: 없거나 깨졌으면 `{}`다.
    - `write_index(postings, updated_at)`: 공고 번호는 숫자 글, `jobId == 'be:' + 번호`, lineKeys는 16진수 64자이어야 한다. 아니면 ValueError다.
    - `write_report(report)`: `schema != SCHEMA_REPORT`이면 ValueError다.

- [ ] **Step 1: 실패하는 시험 쓰기.** lineKey 표는 하나뿐이다. A9가 이 `VECTORS`를 CONTRACT에 그대로 옮기고, C9(웹)는 'A2/A9 표를 따른다'. 값은 sha256으로 따로 구했다. 특수 글자는 모두 이스케이프다(`\xHH`·`\U0000XXXX`). 표는 19행이고 C9 표와 행·차례가 같다(C9는 JS 꼴 `\u{XXXX}`).
  ```python
  K1 = '50a54246292e40ad9fca77c2d7748134717ce14f6f1003227c15260b2c8abbec'   # 'Java 기반 백엔드 개발 경험'
  K2 = '8e31ace2b569f18190366142dccff1840545faa2429612b6bd7e3ef9ee4684fd'   # '자바 개발 경험'
  KD = 'd8218eaac94dee969a01d960cdc353781257a1b7d5af9d992cf49f43bb6ecc35'   # 'Java / Spring 경험'
  KAB = 'c8687a08aa5d6ed2044328fa6a697ab8e96dc34291e8c2034ae8c38e6fcc6d65'  # 'a b'
  KJ = 'c1ba60ce13586503a21a05e9ef0bb959f1ba74a1d37bcfcbf5fc6bfb548f684d'   # 'Java'
  VECTORS = [
      ('Java 기반 백엔드 개발 경험', K1), ('  Java\t기반 백엔드\n\n개발\U00003000경험 ', K1),
      ('자바 개발 경험', K2), (unicodedata.normalize('NFD', '자바 개발 경험'), K2),
      (' Java\U00003000/\t Spring\n경험 ', KD), (unicodedata.normalize('NFD', 'Java / Spring 경험'), KD),
      ('a b', KAB), ('a\x85b', KAB), ('a\xa0b', KAB), ('a\U00002028b', KAB),
      ('a\x1fb', 'f04cdced9736a69da6103f08a4daaf8c485dd481217d218a1b4993c8c3968e13'),   # U+001F는 White_Space가 아님
      ('\x01Java', KJ), ('Java', KJ), ('\xa0Java\U00002028', KJ),                      # 앞뒤 U+0000–0020은 지움(Java trim). 앞뒤 특수 공백은 한 칸이 된 뒤 지움
      ('a\U0000feffb', '47a12dcb64e9ad8dc2c0819464d72388679ea0da7811edea2acedaf2f13deda7'),
      ('a\U0000200bb', '8df62aef5f92e4c30c0c938497f55f60078c361a476e7e0448485194ad79f884'),
      ('\U0000200bReact 경험', '58c557147857973b807b0aac302d55f6eb95fad17dd21d18dcf5317207e595d4'),   # 폭 없는 공백은 공백이 아님
      ('React 경험', '842ad8714f9b2f40e34a9830fe83eca54f6ff7d85fd202e0746f82489b6e0d89'),
      (' \t\n', None)]
  WHITE_SPACE = [chr(c) for c in (*range(0x9, 0xe), 0x20, 0x85, 0xa0, 0x1680, *range(0x2000, 0x200b), 0x2028, 0x2029,
                                  0x202f, 0x205f, 0x3000)]
  def test_line_key_vectors(self):
      for text, want in VECTORS:
          with self.subTest(text=ascii(text)): self.assertEqual(lines.line_key(text), want)
      self.assertEqual(lines.normalize('  Java\t기반 백엔드\n\n개발\U00003000경험 '), 'Java 기반 백엔드 개발 경험')
      self.assertEqual(lines.normalize('\x00Java\x00'), 'Java')
  def test_ws_is_exactly_white_space(self):
      self.assertEqual([c for c in map(chr, range(0x110000)) if lines.WS.fullmatch(c)], WHITE_SPACE)
  def test_make_record_shape(self):
      f = {'status': 'mapped', 'reason': None, 'categories': ['B'], 'names': [{'name': 'Spring Boot',
           'kind': 'backend_framework', 'category': 'B', 'relation': 'choose'}], 'kinds': [], 'branches': [],
           'aiTool': False, 'source': 'team'}
      self.assertEqual(lines.make_record(K1, f, '2026-11-28.1/2026-11-28.1', '2026-11-28T00:00:00Z'),
          {'schema': 'lv-stat-line/1', 'lineKey': K1, 'mapVersion': '2026-11-28.1/2026-11-28.1', **f,
           'cause': None, 'attempts': 0, 'mappedAt': '2026-11-28T00:00:00Z'})
      self.assertEqual(lines.make_record(K1, {**f, 'source': 'llm'}, 'v', 'T', attempts=2)['attempts'], 2)
  def test_write_rejects_text_and_bad_values(self):
      # 'text' 칸 더함 / 'attempts' 칸 뺌 / status 'x' / status mapped + reason 'none' / excluded + reason None / category 'Q' /
      # relation 'maybe' / lineKey 'abc' / cause 'zzz' / source 'haiku' / failed + cause None /
      # undecided + cause 'api_error' / source 'llm' + cause 'no_key' / attempts -1 / attempts True / attempts '1' /
      # failed + cause 'api_error' + attempts 0 / source 'llm' + attempts 0 / mapped + cause 'bad_output' + attempts 0
      # → 모두 ValueError, lines/에 파일이 생기지 않음
  def test_modes_and_no_temp_left(self):   # lines/ 0o700, 기록·색인·보고 파일 0o600, '.'으로 시작하는 파일 없음
  def test_read_ignores_broken_or_mismatched(self):   # 깨진 파일 → None, 다른 lineKey를 담은 파일 → None,
                                                     # attempts 칸이 없는 기록(직접 쓴 파일) → None, read('../x') → ValueError
  def test_index_roundtrip(self):
      store.write_index({'12': {'jobId': 'be:12', 'lineKeys': [K1, K2], 'mappedAt': T}}, T)
      self.assertEqual(read_json(...postings.json), {'schema': 'lv-stat-postings/1', 'updatedAt': T,
                       'postings': {'12': {'jobId': 'be:12', 'lineKeys': [K1, K2], 'mappedAt': T}}})
      # jobId 'be:13' for '12' → ValueError, lineKeys ['x'] → ValueError
  def test_report_schema_checked(self):   # schema가 다르면 ValueError, 맞으면 lines/report.json(0600)
  ```
- [ ] **Step 2: 돌려서 실패 확인.** `python3 -m unittest discover -s lv-stat/service/tests -p 'test_lines.py' -v` → FAIL(`No module named 'lines'`).
- [ ] **Step 3: 구현.** 위 시그니처대로 쓴다. 값 검사는 `record_problems` 하나에 모은다.
- [ ] **Step 4: 돌려서 통과 확인.** 같은 명령 → `OK`(3.10 포함). 그다음 공통 규칙의 날 글자 검사를 `lv-stat/service/lines.py lv-stat/service/tests/test_lines.py`에 돌린다 → `[]`.
- [ ] **Step 5: 커밋.** `git add lv-stat/service/lines.py lv-stat/service/tests/test_lines.py` 다음 `feat(lv-stat): 공고 줄 키와 줄 기록 파일` + 끝줄.

---


### Task 7 (A3): 정의 파일 만들기 1 — 팀 사전과 부록 A (`defs_build.py`, `defs/techs.json`)

**Files:**
- Create: `lv-stat/service/defs_build.py`(개발 때 쓰는 생성기, 표준 라이브러리만), `lv-stat/service/defs/techs.json`(생성기가 쓴다. 손으로 고치지 않는다)
- Test: `lv-stat/service/tests/test_defs_build.py`

**Interfaces:**
- Consumes: A1 `validate`, `load`, `CODES`, `BRANCHES`. 읽기만 하는 `job-skill/db/seed_dictionary.sql`.
- Produces:
  - `DICT_VERSION = '2026-11-28.1'`
  - 경로: `REPO`, `SEED = REPO/job-skill/db/seed_dictionary.sql`, `LV_DICT = REPO/lv-stat/pipeline/lv_dict.py`, `OUT = <service>/defs/techs.json`
  - `parse_seed(sql: str) -> dict`. 돌려주는 칸:

    | 칸 | 모양 | 개수 |
    |---|---|---|
    | capabilities | [(이름, 묶음 \| None, [별칭])], 팀 차례 | 62 |
    | techs | [(이름, [별칭])] | 184 |
    | tech_parent | {자식: 부모} | 17 |
    | links | [(기술, 능력, is_primary)] | 212 |
    | exclude_words | [(종류, 낱말)] | 61 |

    줄 단위로 읽는다. `INSERT INTO capability`·`INSERT INTO tech (`·`UPDATE capability`·`UPDATE tech`·`INSERT INTO tech_capability`·`INSERT INTO exclude_word` 머리로 구역을 바꾸고, 구역마다 행 정규식으로 읽는다. `ARRAY[...]`의 원소는 `'…'`이고 `''`는 `'`로 읽는다.
  - 표(생성기 안):

    | 표 | 용도 |
    |---|---|
    | `CAPABILITIES` | 능력 62줄 |
    | `KINDS` | 종류 |
    | `BRANCH_ROWS` | 갈래 줄 |
    | `QSH_WORDS` / `NONE_WORDS` / `CONFLICT_WORDS` | 뺄 말 |
    | `SCREEN_WORDS` | 화면 말 |
    | `SEC_WORDS` | 보안 일반 말 |
    | `CAP_WORD_STOP` | 능력 말에서 뺄 낱말 |
    | `MERGE` | 다른 기술로 합칠 이름 |
    | `TECH_KIND_BY_CAP` | 주 능력 → 기술 종류 |
    | `CATEGORY_OVERRIDES` | 기술별 카테고리 |
    | `KIND_OVERRIDES` | 기술별 종류 |
    | `QSH_TECHS` | Q·S·H 기술 |
    | `DROP_ALIASES` | 지울 별칭 |
  - `build(seed_text=None) -> dict`: 같은 입력이면 같은 결과다. `dump(data) -> str`는 `json.dumps(data, ensure_ascii=False, indent=1) + '\n'`이다.
  - `main(argv=None) -> int`: `[--check] [--out PATH]`. 기본은 OUT에 쓰고 0을 돌려준다. `--check`는 파일이 `dump(build())`와 같으면 `OK`를 찍고 0, 다르면 `정의 파일이 만든 결과와 다릅니다: python3 -I lv-stat/service/defs_build.py`를 찍고 1을 돌려준다.
- 만드는 규칙:
  - **능력 62줄.** 팀 차례로 쓴다. 줄마다 `{name, categories, apply, branch, kind, qsh, aiTool, when, words}`이다. 아래 표에 적지 않은 칸은 기본값이다: apply = categories, branch·kind None, qsh·aiTool False, when []. 카테고리는 부록 A 그대로다.

    | # | 능력 | categories | 다른 칸 |
    |---|---|---|---|
    | 1 | 프로그래밍 언어 | L | |
    | 2 | SQL | L D | |
    | 3 | 백엔드 프레임워크 | B | kind backend_framework |
    | 4 | ORM·데이터 접근 | D | kind orm |
    | 5 | API 설계 | B | when [{words: SCREEN_WORDS, apply: [F], qsh: false, ask: true}] |
    | 7 | 이벤트 기반 아키텍처 | — | branch async(apply []) |
    | 8 | 보안·인증 | B | when [{words: SEC_WORDS, apply: [], qsh: true, ask: false}] |
    | 9 | 프론트엔드 프레임워크 | F | kind frontend_framework |
    | 10 | 테스트 자동화 | — | qsh true |
    | 12 | 모바일 앱 | F | branch mobile |
    | 13 | 데이터베이스 | D | |
    | 14 | 관계형 DB | D | kind rdbms |
    | 15 | NoSQL DB | D | kind nosql |
    | 16 | DB 설계·튜닝 | D | |
    | 18 | 데이터 파이프라인 | E | |
    | 19 | 데이터 플랫폼 | E | branch dataplatform |
    | 20 | BI·시각화 | — | when [{words: SCREEN_WORDS, apply: [F], qsh: false, ask: true}] |
    | 22 | 메시지 브로커 | B E | kind mq |
    | 23 | 클라우드 | O | kind cloud |
    | 24, 25 | 컨테이너, 컨테이너 오케스트레이션 | O | kind container |
    | 26 | 서버리스·호스팅 | O D F | apply [] |
    | 27 | IaC | O | kind iac |
    | 28 | CI/CD | O | kind ci |
    | 31 | 웹·WAS 서버 | B | kind was |
    | 34 | 머신러닝·딥러닝 | A | branch ml |
    | 35 | 딥러닝 프레임워크 | A | kind ml_framework |
    | 36 | LLM 응용 | A | branch llm |
    | 37 | LLM 파인튜닝·서빙 | A | branch finetune_serving |
    | 38 | 모델 경량화·최적화 | A | |
    | 39 | MLOps | A | branch mlops |
    | 42 | AI 코딩 도구 | A | aiTool true |
    | 46 | 벡터 DB | A | kind vector_db |
    | 47 | 실시간 처리 | B | branch realtime |
    | 48 | 외부 플랫폼 연동 | B F | apply [B], branch external, when [{words: SCREEN_WORDS, apply: [F], qsh: false, ask: true}] |
    | 49 | 배치 처리 | B | branch batch |
    | 50 | 백엔드 개발 | B | |
    | 57 | 컴퓨터 비전 | A | branch vision |
    | 그 밖 24줄 | (6·11·17·21·29·30·32·33·40·41·43·44·45·51~56·58~62) | — | 위 7·10·20번과 합쳐 카테고리 없음 27줄(부록 A) |

    `ask`인 when 줄의 apply는 LLM을 부를 수 없을 때 쓰는 대체 답이다. 5·20·48번의 화면 말은 부록 A대로 F다(연동·화면 개발 뜻).

    능력의 `words`는 [이름] + 팀 별칭에서 아래를 뺀 것이다.
    - `CAP_WORD_STOP`: 팀 '일반 낱말' 11개 ∪ {`API`, `프론트엔드`, `모바일`, `기타`}
    - 한글 1음절 글과 ASCII 1자 글
    - 앞선 표에 이미 있는 말. 앞서는 차례는 기술 > 종류 > 갈래 > 뺄 말 > 능력이다.
  - **종류 30개**(categories, words). C2의 `kind` 값이다.

    | 종류 | categories | words |
    |---|---|---|
    | language | L | — |
    | backend_framework | B | 백엔드 프레임워크, 웹 프레임워크, 서버 프레임워크 |
    | frontend_framework | F | 프론트엔드 프레임워크, 프론트 프레임워크, SPA 프레임워크 |
    | mobile_framework | F | — |
    | markup | F | — |
    | orm | D | ORM |
    | rdbms | D | RDBMS, RDB, 관계형 DB, 관계형 데이터베이스, 관계형 |
    | nosql | D | NoSQL, 비관계형 DB, 비관계형 |
    | mq | B E | 메시지 큐, 메시지 브로커, Message Queue, Message Broker, MQ, Queue |
    | data_tool | E | — |
    | data_platform | E | — |
    | cloud | O | 클라우드, Cloud, 퍼블릭 클라우드, 클라우드 환경, Cloud Native, 클라우드 네이티브 |
    | container | O | 컨테이너, Container, 컨테이너 오케스트레이션 |
    | serverless | O | 서버리스, Serverless |
    | baas | D F | BaaS |
    | iac | O | IaC, laC, Infrastructure as Code |
    | ci | O | CI/CD, CICD, Cl/CD, 배포 파이프라인, 배포 자동화, DevOps, GitOps |
    | api | B | — |
    | auth | B | — |
    | was | B | WAS |
    | realtime_tech | B | — |
    | external_api | B F | — |
    | ml_framework | A | 딥러닝 프레임워크, AI 프레임워크, AI프레임워크, ML 프레임워크, 머신러닝 프레임워크 |
    | llm_framework | A | LLM 프레임워크 |
    | llm_api | A | LLM API |
    | llm_serving | A | — |
    | vector_db | A | 벡터 DB, 벡터DB, Vector DB, VectorDB, 벡터 데이터베이스 |
    | ml_technique | A | — |
    | ai_tool | A | AI 코딩 도구, AI 개발 도구, AI개발 도구, AI 코딩 어시스턴트, 코딩 어시스턴트, 바이브 코딩, Vibe Coding, 에이전틱 코딩 도구 |
    | other | — | — |

    `members`는 그 kind를 가진 기술 이름의 정렬이다.
  - **갈래 12줄.** BRANCHES 차례로 쓰고, external은 B 다음에 F를 쓴다. evidence는 부록 A '이유' 칸을 줄인 글이다.

    | 갈래 | words |
    |---|---|
    | async/B | 비동기, Async, asynchronous, 이벤트 기반 처리, 메시지 기반 처리 |
    | realtime/B | 실시간 통신, 실시간 동기화, 실시간 채팅, 양방향 통신 |
    | batch/B | 배치 처리, 배치 프로그램, 배치 작업, 배치 시스템, 배치 서버, 스케줄러, 스케줄링, 정기 작업, Batch |
    | external/B | 외부 API, 외부 시스템 연동, 외부 플랫폼, 외부 서비스 연동, 서드파티, 써드파티, 3rd party, Third Party, 결제 연동, 결제 API, 결제 시스템 연동, PG 연동, PG사, 오픈 API, Open API |
    | external/F | 지도 API, 지도 SDK, 결제 SDK, 클라이언트 SDK |
    | dataplatform/E | 데이터 웨어하우스, Data Warehouse, DW, DataLake, 데이터 레이크, Data Lake, 레이크하우스, Lakehouse, 데이터 마트, Data Mart, 데이터 플랫폼 |
    | mobile/F | 모바일 앱, 모바일 애플리케이션, 하이브리드 앱, 크로스 플랫폼 앱, 네이티브 앱, Android, 안드로이드, iOS |
    | ml/A | 머신러닝, 머신 러닝, 딥러닝, 딥 러닝, 답러닝, Machine Learning, Deep Learning, NLP, 자연어 처리, 모델 학습, 학습 데이터, ML 모델, 추천 모델, 예측 모델, 피처 엔지니어링, Feature Engineering |
    | llm/A | LLM, 생성형 AI, 생성 AI, Generative AI, GenAI, Gen AI, 프롬프트, Prompt, 프롬프트 설계, AI 에이전트, AI Agent, Agent, 에이전트, 에이전트 도구 호출, AI 오케스트레이션, 챗봇, Chatbot, GPT |
    | finetune_serving/A | 파인튜닝, 파인 튜닝, Fine-Tuning, Fine Tuning, Finetuning, sLLM, 모델 서빙, Model Serving, 추론 서버, 추론 서빙 |
    | mlops/A | MLOps, ML 파이프라인, 모델 배포, 모델 운영, 모델 모니터링, Kubeflow, MLflow |
    | vision/A | 컴퓨터 비전, Computer Vision, 머신비전, 머신 비전, AI·머신비전, 영상처리, 영상 처리, 비전 AI, 이미지 인식, 객체 탐지, Object Detection, OCR |

    `SLLM`·`sLLM`은 casefold가 같다. 짧지 않은 말이라 대소문자를 가리지 않으므로 하나만 남긴다(`sLLM`).
  - **뺄 말.**
    - `SEC_WORDS`: 시큐어 코딩, 보안 취약점, 취약점 분석, 취약점 진단, 모의 해킹, 모의해킹, 침투 테스트, 정보보안, 정보 보안, 보안 정책, ISMS, OWASP, Zero Trust, 개인정보보호, 웹 보안, 보안 관제
    - `QSH_WORDS` = Q + SEC_WORDS + H
      - Q: 테스트 코드, 단위 테스트, 통합 테스트, 테스트 케이스, 테스트 자동화, TDD, BDD, E2E, 코드 리뷰, 코드 품질, 정적 분석, 리팩토링, 리팩터링, 클린 코드, Clean Code, QA
      - H: 임베디드, Embedded, 펌웨어, Firmware, RTOS, MCU, 마이크로컨트롤러, 아두이노, Arduino, 라즈베리파이, Raspberry Pi, FPGA, 디바이스 드라이버, PLC, 회로 설계
    - `NONE_WORDS`: 경력, 년 이상, 년차, 신입, 학력, 학사, 석사, 박사, 전공, 졸업, 대졸, 외국어, 영어, 일본어, 중국어, 토익, TOEIC, OPIc, 병역, 군필, 출퇴근, 거주, 근무 가능, 재택, 입사 가능, 커뮤니케이션, 소통, 협업, 책임감, 주도적, 적극적, 열정, 성실, 논리적, 문제 해결, 팀워크, 원활한, 학습 의지, 태도, 도메인 지식, 이해도
    - `CONFLICT_WORDS`: 자격증, 자격 보유, 자격 소지, 자격 취득, Certified, Certification, 인증 보유, SQLD, SQLP, ADsP, 정보처리기사, SAA, CKA, CKAD
    - `SCREEN_WORDS`: 화면, 프론트엔드, 프론트, 클라이언트, UI, 웹 페이지, 앱 화면

    모든 말 목록에 「Claude 임시값」 주석을 단다.
  - **기술(A3 몫: 팀 사전 184개).**
    - `MERGE = {'PL/SQL': 'SQL', 'Torch': 'PyTorch', 'Spring Framework': 'Spring'}`. 합친 이름은 대상 기술의 별칭이 된다.
    - categories: `CATEGORY_OVERRIDES`에 있으면 그 값, 없으면 주 능력(그 기술의 `is_primary` 연결 중 첫 줄)의 categories다.
    - kind: `KIND_OVERRIDES`에 있으면 그 값, 없으면 `TECH_KIND_BY_CAP[주 능력]`, 그것도 없으면 `other`다. categories가 비면 언제나 `other`다.
    - qsh: `QSH_TECHS = {'Jest', 'Storybook'}`에 있으면 참이다.
    - aliases: 팀 별칭에서 `DROP_ALIASES = {'노드'}`를 뺀다.
    - detect는 모두 빈 목록, detectable = (kind == 'language'), noScan·caseSensitive = []이다.
    - `CATEGORY_OVERRIDES`(부록 A 구성 기술별):

      | 기술 | categories |
      |---|---|
      | Kafka, Athena | E |
      | RabbitMQ, NATS, SQS | B |
      | Redis, ElastiCache | B D |
      | S3 | O B |
      | RDS, Aurora, DynamoDB | D |
      | Lambda, EC2, ECS, EKS, CloudFormation, Serverless Framework, Vercel | O |
      | Supabase | D F |
      | Firebase | D F |
      | GraphQL | B F |
      | API Gateway, DMS, HashiCorp Vault, Boundary, Phaser, Apache, Nginx, Lakeview | — |

      Firebase(부록 A 26번)는 이름 둘로 나눈다(R30). `Firebase`는 D·F(BaaS·Firestore)이고 SDK(Firestore·인증 등)를 쓴 근거로 잰다. 배포(firebase.json의 hosting·functions, `firebase deploy`)는 O만 가진 이름 `Firebase Hosting`(A4)이 맡고, B5가 `paas.firebase` 근거에서 그 이름을 낸다. 그래서 'Firebase'만 적힌 줄은 D·F 축만 받고 O 축은 받지 않는다. 생성기 표 옆에 이 주석을 단다.
    - `KIND_OVERRIDES`:

      | 기술 | kind |
      |---|---|
      | S3, EC2 | cloud |
      | RDS, Aurora | rdbms |
      | DynamoDB, ElastiCache | nosql |
      | SQS | mq |
      | Lambda, Serverless Framework, Vercel | serverless |
      | ECS, EKS | container |
      | CloudFormation | iac |
      | Athena | data_platform |
      | Supabase, Firebase | baas |
      | HTML, CSS | markup |
    - `TECH_KIND_BY_CAP`:

      | 주 능력 | kind |
      |---|---|
      | 프로그래밍 언어, SQL | language |
      | 백엔드 프레임워크 | backend_framework |
      | ORM·데이터 접근 | orm |
      | API 설계 | api |
      | 보안·인증 | auth |
      | 프론트엔드 프레임워크 | frontend_framework |
      | 모바일 앱 | mobile_framework |
      | 관계형 DB | rdbms |
      | NoSQL DB | nosql |
      | 데이터 파이프라인 | data_tool |
      | 데이터 플랫폼 | data_platform |
      | 메시지 브로커 | mq |
      | 클라우드 | cloud |
      | 컨테이너, 컨테이너 오케스트레이션 | container |
      | 서버리스·호스팅 | serverless |
      | IaC | iac |
      | CI/CD | ci |
      | 웹·WAS 서버 | was |
      | 딥러닝 프레임워크 | ml_framework |
      | LLM 응용 | llm_framework |
      | LLM 파인튜닝·서빙 | llm_serving |
      | 모델 경량화·최적화 | ml_technique |
      | AI 코딩 도구 | ai_tool |
      | 벡터 DB | vector_db |
      | 실시간 처리 | realtime_tech |
      | 외부 플랫폼 연동 | external_api |
  - 목록은 casefold 정렬 다음 원래 글 차례로 쓰고 겹치는 것은 뺀다. 예외 셋: 능력은 팀 차례, 갈래 줄은 BRANCHES 차례, 카테고리는 CODES 차례다.

- [ ] **Step 1: 실패하는 시험 쓰기.** 팀 사전 파일이 필요한 시험에는 `@unittest.skipUnless(os.path.isfile(SEED), '팀 사전이 없는 사본')`을 붙인다.
  ```python
  def test_parse_seed_counts(self):
      s = defs_build.parse_seed(open(SEED, encoding='utf-8').read())
      self.assertEqual([len(s[k]) for k in ('capabilities', 'techs', 'tech_parent', 'links', 'exclude_words')], [62, 184, 17, 212, 61])
      self.assertEqual(s['capabilities'][0], ('프로그래밍 언어', '언어', ['개발언어', '개발 언어', '백엔드 언어']))
      self.assertEqual(s['capabilities'][-1], ('기타', None, []))
      self.assertIn(('Spring Boot', ['SpringBoot', '스프링 부트']), s['techs'])
      self.assertEqual(s['tech_parent']['S3'], 'AWS'); self.assertIn(('Kafka', '메시지 브로커', True), s['links'])
      self.assertIn(('LLM 모델', 'gpt'), s['exclude_words'])
  def test_committed_file_is_valid(self):        # 사전 파일 없이도 돎
      d = defs.load(); self.assertEqual(d.dict_version, defs_build.DICT_VERSION)
  def test_capabilities_follow_appendix_a(self):
      caps = list(self.d.capabilities.values())
      self.assertEqual([c['name'] for c in caps], [c[0] for c in self.seed['capabilities']])
      self.assertEqual(sum(1 for c in caps if c['categories']), 35)
      self.assertEqual({k: sum(k in c['categories'] for c in caps) for k in defs.CODES},
                       {'L': 2, 'O': 6, 'B': 9, 'E': 3, 'D': 7, 'F': 4, 'A': 9})
      self.assertEqual({(c['name'], c['branch']) for c in caps if c['branch']}, {('이벤트 기반 아키텍처', 'async'),
          ('모바일 앱', 'mobile'), ('데이터 플랫폼', 'dataplatform'), ('머신러닝·딥러닝', 'ml'), ('LLM 응용', 'llm'),
          ('LLM 파인튜닝·서빙', 'finetune_serving'), ('MLOps', 'mlops'), ('실시간 처리', 'realtime'),
          ('외부 플랫폼 연동', 'external'), ('배치 처리', 'batch'), ('컴퓨터 비전', 'vision')})
  def test_decided_capability_rows(self):
      c = self.d.capabilities
      self.assertEqual((c['이벤트 기반 아키텍처']['categories'], c['이벤트 기반 아키텍처']['apply']), ([], []))
      self.assertEqual(c['보안·인증']['when'], [{'words': defs_build.SEC_WORDS, 'apply': [], 'qsh': True, 'ask': False}])
      self.assertTrue(c['테스트 자동화']['qsh']); self.assertEqual(c['버전 관리']['categories'], [])
      self.assertEqual((c['메시지 브로커']['apply'], c['메시지 브로커']['kind']), (['B', 'E'], 'mq'))
      self.assertEqual(c['SQL']['categories'], ['L', 'D']); self.assertTrue(c['AI 코딩 도구']['aiTool'])
      self.assertEqual((c['외부 플랫폼 연동']['categories'], c['외부 플랫폼 연동']['apply']), (['B', 'F'], ['B']))
      screen = [{'words': defs_build.SCREEN_WORDS, 'apply': ['F'], 'qsh': False, 'ask': True}]   # 부록 A 5·20·48번: 화면 뜻이면 F
      for name in ('API 설계', 'BI·시각화', '외부 플랫폼 연동'): self.assertEqual(c[name]['when'], screen, name)
      self.assertEqual(c['서버리스·호스팅']['apply'], [])
  def test_branch_rows(self):   # 12줄, 이름 모음 == BRANCHES, external 줄의 카테고리 ['B', 'F'] 차례, 줄마다 words·evidence 있음
  def test_kinds(self):          # 이름 30개가 위 표와 같음, mq ['B','E'], baas ['D','F'], external_api ['B','F'], other []
  def test_seed_techs_resolve_and_merge(self):
      for name, _ in self.seed['techs']: self.assertIsNotNone(self.d.canonical(name), name)
      self.assertEqual([self.d.canonical(x) for x in ('PL/SQL', 'Torch', 'Spring Framework')], ['SQL', 'PyTorch', 'Spring'])
      self.assertIsNone(self.d.canonical('노드'))                 # 팀 별칭이지만 오탐이라 뺌
  def test_decided_tech_categories(self):
      want = {'Kafka': ['E'], 'Redis': ['B', 'D'], 'SQL': ['L', 'D'], 'Git': [], 'GitHub': [], 'GitHub Actions': ['O'],
              'Spring Security': ['B'], 'OAuth': ['B'], 'HashiCorp Vault': [], 'Node.js': ['B'], 'S3': ['O', 'B'],
              'ElastiCache': ['B', 'D'], 'SQS': ['B'], 'RDS': ['D'], 'Supabase': ['D', 'F'], 'Firebase': ['D', 'F'],
              'Pandas': [], 'Phaser': [], 'Jest': [], 'Nginx': [], 'YouTube API': ['B', 'F'], 'GraphQL': ['B', 'F'],
              'Tanstack Query': ['F'], 'HTML': ['F']}
      self.assertEqual({n: self.d.techs[n]['categories'] for n in want}, want)
      self.assertTrue(self.d.techs['Jest']['qsh']); self.assertEqual(self.d.techs['Git']['kind'], 'other')
  def test_capability_words_dedupe(self):
      self.assertEqual(self.d.capabilities['기타']['words'], [])
      self.assertTrue({'백엔드 개발', 'Backend 개발', '서버 개발'} <= set(self.d.capabilities['백엔드 개발']['words']))
      self.assertNotIn('DW', self.d.capabilities['데이터 플랫폼']['words'])   # 갈래 말로 감
  def test_committed_file_matches_build(self):   # dump(build()) == OUT 파일 글
  def test_check_cli(self):   # main(['--check']) == 0, 한 글자 바꾼 임시 사본으로 main(['--check', '--out', tmp]) == 1
  ```
- [ ] **Step 2: 돌려서 실패 확인.** `python3 -m unittest discover -s lv-stat/service/tests -p 'test_defs_build.py' -v` → FAIL(`No module named 'defs_build'`).
- [ ] **Step 3: 구현.** 표를 쓰고 `python3 -I lv-stat/service/defs_build.py`로 `defs/techs.json`을 만든다. 생성기 머리에 두 가지를 적는다. ① 이 파일이 정의의 원본이다. ② 고치면 `DICT_VERSION`을 올리고 다시 만든다.
- [ ] **Step 4: 돌려서 통과 확인.** `python3 -m unittest discover -s lv-stat/service/tests -p 'test_defs*.py' -v` → `OK`(test_defs·test_defs_build, 3.10 포함).
- [ ] **Step 5: 커밋.** `git add lv-stat/service/defs_build.py lv-stat/service/defs/techs.json lv-stat/service/tests/test_defs_build.py` 다음 `feat(lv-stat): 정의 파일 만들기(팀 사전·부록 A 능력·종류·갈래)` + 끝줄.

---


### Task 8 (A4): 정의 파일 만들기 2 — 이름 표·별칭·코드 탐지·잴 수 있는지

**Files:**
- Modify: `lv-stat/service/defs_build.py`. A3의 표 다음에 새 표를 더하고 `build()`를 늘린다.
- 다시 생성: `lv-stat/service/defs/techs.json`
- Test: `lv-stat/service/tests/test_defs_build.py`(시험을 더한다)

**Interfaces:**
- Consumes: A3 `build`, `parse_seed`. 읽기만 하는 `lv-stat/pipeline/lv_dict.py`의 `JAVA`·`PY`·`NPM`·`NPM_EXACT`·`NPM_SCOPE`.
- Produces:
  - `load_lv_dict(path=LV_DICT)`: importlib로 파일 경로에서 불러온다.
  - `lv_dict_names(mod) -> set[str]`: None이 아닌 도구 이름 241개다.
  - 새 표: `EXTRA_TECHS`, `EXTRA_ALIASES`, `NO_SCAN`, `CASE_SENSITIVE`, `LVDICT_NAME_MAP`, `DETECT_EXTRA`, `UNDETECTABLE`
  - techs.json 머리 칸: `source = {'seedSha256': <팀 사전 파일 바이트의 sha256>, 'lvDictSha256': <lv_dict.py의 sha256>}`
- 규칙:
  - **`EXTRA_TECHS`**(팀 사전에 없는 이름). 표의 이름이 별칭으로 쓰였다면 그 기술이다.

    | 종류 | categories | 이름(별칭) | 비고 |
    |---|---|---|---|
    | language | L | Dart(다트), Ruby(루비), Scala(스칼라), Objective-C, Shell(Bash, Shell Script, 쉘, 셸, 쉘 스크립트, 셸 스크립트), PowerShell(Power Shell, 파워쉘, 파워셸), R, Lua, Groovy, Cuda, F# | score.ts의 24개 언어와 맞춘다 |
    | orm | D | Prisma, TypeORM, Sequelize, Drizzle(Drizzle ORM), jOOQ, Exposed, SQLModel, Peewee, Tortoise ORM | |
    | backend_framework | B | Spring Batch(스프링 배치), Spring Cloud(스프링 클라우드), Koa(Koa.js), Fastify, Hono, Ktor, Servlet(JSP, 서블릿, Servlet/JSP) | |
    | auth | B | JWT(JSON Web Token), Keycloak | |
    | api | B | Swagger(OpenAPI, Swagger/OpenAPI, SpringDoc) | |
    | mq | B | Celery, BullMQ, ActiveMQ, RocketMQ | |
    | data_tool | E | dbt, Flink(Apache Flink) | |
    | frontend_framework | F | Svelte(SvelteKit) | |
    | markup | F | Tailwind CSS(Tailwind, TailwindCSS) | |
    | mobile_framework | F | Expo | |
    | llm_api | A | OpenAI(OpenAI API, 오픈AI), Anthropic(Anthropic API, Claude API), Gemini API, Ollama | 정규 이름은 `OpenAI`, `OpenAI API`는 별칭 |
    | ml_framework | A | Hugging Face Transformers(Transformers, Hugging Face, HuggingFace, 허깅페이스), scikit-learn(sklearn, 사이킷런), XGBoost, YOLO | |
    | llm_framework | A | Spring AI, LangChain4j, MCP(MCP SDK, Model Context Protocol) | |
    | vector_db | A | pgvector | |
    | ai_tool | A | GitHub Copilot(Copilot, 코파일럿), Claude Code(클로드 코드), Windsurf | |
    | iac | O | Pulumi, AWS CDK(CDK) | AWS CDK는 B5가 `cdk deploy`에서 내는 대상 이름(R38) |
    | ci | O | GitLab CI(GitLab CI/CD) | |
    | serverless | O | Heroku(헤로쿠), Netlify, Render(Render.com), Railway, Fly.io, Koyeb, Dokku, CapRover, Elastic Beanstalk(AWS Elastic Beanstalk, Beanstalk), Amplify(AWS Amplify), App Runner(AWS App Runner, AppRunner), Firebase Hosting(Firebase 호스팅, 파이어베이스 호스팅) | B5가 배포 근거에서 내는 대상 이름(Firebase Hosting은 `paas.firebase`, R30) |
    | cloud | O | DigitalOcean(Digital Ocean, 디지털오션) | 같음 |
    | container | O | Helm | 같음 |
    | external_api | B | Toss Payments(토스페이먼츠, 토스 페이먼츠), PortOne(포트원, 아임포트, Iamport), Stripe | |
    | other | — | Jira(지라), Confluence(컨플루언스), OpenCV | |
    | other | — | JUnit, pytest, Mockito, Cypress, Playwright, Selenium, Vitest, k6, nGrinder, JMeter, Locust, Gatling, SonarQube | qsh 참 |

    배포 대상 이름이 정의에 없으면 그 근거는 작업자에서 `unmapped`로 버려지고, 그 이름이 적힌 줄은 O 전체 LV를 받는다(설계 2장 '실패로 볼 것'). 그래서 O 기술로 둔다.
  - **`EXTRA_ALIASES`**(팀 기술에 더함. keys.py의 한글·영문 표기 포함).

    | 기술 | 별칭 |
    |---|---|
    | Spring | 스프링, Spring MVC |
    | Spring Boot | Spring-Boot |
    | Java | 자바 |
    | JavaScript | 자바스크립트, 자바 스크립트, Java Script |
    | TypeScript | 타입스크립트 |
    | Kotlin | 코틀린 |
    | Python | 파이썬 |
    | Node.js | 노드JS, 노드 JS |
    | NestJS | 네스트JS, Nest.js |
    | Django | 장고 |
    | React | 리액트, React.js, ReactJS |
    | React Native | 리액트 네이티브 |
    | Vue | 뷰JS |
    | MyBatis | 마이바티스 |
    | Spring Security | 스프링 시큐리티 |
    | PostgreSQL | 포스트그레스, 포스트그레SQL, Postgres |
    | Oracle | 오라클, Oracle DB |
    | MongoDB | 몽고DB, 몽고 DB |
    | Redis | 레디스 |
    | Elasticsearch | 엘라스틱서치, 엘라스틱 서치, OpenSearch, ELK |
    | Kafka | 카프카, Apache Kafka |
    | Docker | 도커 |
    | Kubernetes | 쿠버네티스, k8s |
    | Jenkins | 젠킨스 |
    | Terraform | 테라폼 |
    | AWS | Amazon Web Services, 아마존 웹 서비스 |
    | GCP | Google Cloud, Google Cloud Platform, 구글 클라우드 |
    | Azure | 애저, Microsoft Azure |
    | Linux | 리눅스 |
    | GitHub | 깃허브 |
    | WebSocket | 웹 소켓, Socket.IO |
    | Prometheus | 프로메테우스 |
    | Grafana | 그라파나 |
    | LangChain | 랭체인 |
    | PyTorch | 파이토치 |
    | TensorFlow | 텐서플로 |
    | C# | .NET, 닷넷 |
    | Flutter | 플러터 |
    | Firebase | 파이어베이스 |
    | Apache Airflow | Airflow, 에어플로우 |
    | Spark | Apache Spark |
    | Iceberg | Apache Iceberg |
    | Hadoop | Apache Hadoop |
    | Tanstack Query | TanStack Query, React Query |
    | Lambda | AWS Lambda |
    | Chroma | (팀 별칭 ChromaDB) |
  - **오탐 고침.**
    - `DROP_ALIASES`에 `노드`를 둔다. `뷰`·`깃`·`네스트`는 별칭으로 만들지 않는다.
    - `NO_SCAN = {'Lambda': ['Lambda'], 'YouTube API': ['YouTube'], 'Boundary': ['Boundary'], 'Render': ['Render']}`. 이 글은 찾기에만 쓰고 줄 글 훑기에는 쓰지 않는다(`Render`는 'React render 최적화' 같은 줄의 오탐을 막는다. 줄 글에서는 `Render.com`으로 찾는다).
    - `CASE_SENSITIVE = {'Cursor': ['Cursor']}`
    - 모델 이름(팀 'LLM 모델' 16개)은 어느 기술의 이름·별칭도 아니다. keys.py의 `gpt[\s-]*(api|\d)`→OpenAI 대응과 `chatgpt|claude`→AI 도구 대응을 옮기지 않는다.
    - 'Reactive'를 React로 세는 오탐은 A5의 낱말 경계로 고친다.
  - **`LVDICT_NAME_MAP`**: lv_dict 도구 이름 241개 모두가 정규 이름 또는 None에 대응한다.
    - 같은 이름의 기술이 있으면 그 기술이다.
    - 이름을 바꾸는 것: OpenAI API→OpenAI, Anthropic API→Anthropic, AWS SQS→SQS, SQL Server→MS-SQL, TanStack Query→Tanstack Query, OpenSearch→Elasticsearch, Transformers→Hugging Face Transformers, MCP SDK→MCP, Swagger/OpenAPI→Swagger, Django REST framework→Django, NestJS Microservices→NestJS, React Router→React, Kotlin JDSL→JPA, Spring Data·Spring JDBC·Spring AOP·Spring Mail·Spring Retry→Spring, Spring Cloud Gateway·Spring Cloud Stream·Eureka·OpenFeign→Spring Cloud, 포트원·아임포트·Iamport→PortOne.
    - None으로 두는 것: AWS SDK, Azure, Azure SDK, Google Cloud, Google Cloud SDK, OCI SDK, Google Pub/Sub. 부록 A 23번은 클라우드 이름을 배포 근거로만 붙이라고 하므로 SDK를 써서는 세지 않는다. 벡터 DB(여러 기술을 묶은 이름이라 아래 `DETECT_EXTRA`가 기술마다 준다), 상태 관리, 입력 검증과 유틸·캐시·스케줄러·HTTP 도구도 None이다.
  - **detect**(꼴은 C1 'detect 꼴' 표가 유일한 기준이다. B7·B8이 그대로 읽는다).
    - lv_dict에서 옮긴다.
      - JAVA의 접두어 → `java:<접두어>`
      - PY의 키 → `py:<모듈>`
      - NPM·NPM_EXACT의 키 → `js:<이름>`과 `npm:<이름>`
      - NPM_SCOPE의 접두어 → `js:<접두어>`와 `npm:<접두어>`
      - `lookup()`의 `react-native-` 규칙 → React Native에 `js:react-native-*`, `npm:react-native-*`
    - 그다음 `DETECT_EXTRA`를 더한다.

      | 기술 | deps | imports | files | configs |
      |---|---|---|---|---|
      | Spring Boot | maven:org.springframework.boot:* | java:org.springframework.boot | | |
      | Tomcat | maven:org.springframework.boot:spring-boot-starter-web, …:spring-boot-starter-tomcat | | | server.tomcat. |
      | REST API | | java:org.springframework.web.bind.annotation, py:fastapi, py:rest_framework, js:express, js:@nestjs/common | | |
      | JWT | npm:jsonwebtoken, pypi:pyjwt, maven:io.jsonwebtoken:* | java:io.jsonwebtoken, java:com.auth0.jwt, py:jwt, js:jsonwebtoken, js:jose | | |
      | OAuth | | java:org.springframework.security.oauth2, py:authlib, js:passport-google-oauth20, js:@react-oauth/google | | |
      | Swagger | maven:org.springdoc:*, maven:io.springfox:* | | | |
      | MySQL | maven:com.mysql:mysql-connector-j, maven:mysql:mysql-connector-java, npm:mysql, npm:mysql2, pypi:mysqlclient, pypi:pymysql | | | jdbc:mysql:, mysql:// |
      | PostgreSQL | maven:org.postgresql:postgresql, npm:pg, pypi:psycopg, pypi:psycopg2, pypi:psycopg2-binary, pypi:asyncpg | | | jdbc:postgresql:, postgres://, postgresql:// |
      | MariaDB | maven:org.mariadb.jdbc:mariadb-java-client, npm:mariadb | | | jdbc:mariadb: |
      | Oracle | maven:com.oracle.database.jdbc:*, npm:oracledb, pypi:oracledb | | | jdbc:oracle: |
      | MS-SQL | maven:com.microsoft.sqlserver:mssql-jdbc, npm:mssql, pypi:pymssql | | | jdbc:sqlserver: |
      | SQLite | npm:sqlite3, npm:better-sqlite3, maven:org.xerial:sqlite-jdbc | py:sqlite3 | | jdbc:sqlite:, sqlite:/// |
      | Tibero | | | | jdbc:tibero: |
      | MongoDB | | | | mongodb://, mongodb+srv:// |
      | Redis | | | | redis://, rediss://, spring.data.redis, spring.redis |
      | Supabase | pub:supabase_flutter, pub:supabase | pub:supabase_flutter, pub:supabase | | |
      | Firebase | pub:firebase_core, pub:cloud_firestore, pub:firebase_auth | pub:firebase_core, pub:cloud_firestore, pub:firebase_auth | | |
      | Firebase Hosting | | | firebase.json, **/firebase.json | firebase deploy |
      | Flutter | pub:flutter | pub:flutter | pubspec.yaml, **/pubspec.yaml | |
      | Chroma | pypi:chromadb, npm:chromadb | py:chromadb, js:chromadb | | |
      | Qdrant | pypi:qdrant-client, npm:@qdrant/js-client-rest | py:qdrant_client, js:@qdrant/js-client-rest | | |
      | Milvus | pypi:pymilvus, npm:@zilliz/milvus2-sdk-node | py:pymilvus, js:@zilliz/milvus2-sdk-node | | |
      | Pinecone | pypi:pinecone, pypi:pinecone-client, npm:@pinecone-database/pinecone | py:pinecone, js:@pinecone-database/pinecone | | |
      | Weaviate | pypi:weaviate-client, npm:weaviate-client, npm:weaviate-ts-client | py:weaviate, js:weaviate-client, js:weaviate-ts-client | | |
      | Docker | | | Dockerfile, **/Dockerfile, *.dockerfile, **/*.dockerfile | |
      | Kubernetes | | | **/kustomization.yaml, **/Chart.yaml | kubectl apply, helm upgrade, helm install |
      | Helm | | | Chart.yaml, **/Chart.yaml | helm upgrade, helm install |
      | GitHub Actions | | | .github/workflows/*.yml, .github/workflows/*.yaml | |
      | Terraform | | | *.tf, **/*.tf | terraform apply |
      | Ansible | | | ansible.cfg | ansible-playbook |
      | ArgoCD | | | | argocd app sync |
      | Serverless Framework | | | serverless.yml, serverless.yaml, serverless.ts | |
      | Vercel | | | vercel.json | vercel deploy |
      | CloudFormation | | | | aws cloudformation deploy |
      | Pulumi | | | Pulumi.yaml | pulumi up |
      | AWS CDK | | | cdk.json | cdk deploy |
      | AWS | | | | aws-actions/configure-aws-credentials, aws s3 sync, aws ecs update-service, aws deploy |
      | GCP | | | | google-github-actions/, gcloud run deploy, gcloud app deploy |
      | Azure | | | | azure/login, azure/webapps-deploy, az webapp |
      | Cloudflare | | | wrangler.toml | wrangler deploy, cloudflare/wrangler-action |
      | Lambda | | | template.yaml, samconfig.toml | aws lambda update-function-code, sam deploy |
      | ECS | | | | aws-actions/amazon-ecs-deploy-task-definition, aws ecs update-service |
      | Heroku | | | Procfile, **/Procfile, heroku.yml, **/heroku.yml | heroku |
      | Netlify | | | netlify.toml, **/netlify.toml | netlify |
      | Render | | | render.yaml, render.yml, **/render.yaml, **/render.yml | api.render.com, render-deploy |
      | Railway | | | railway.json, railway.toml, **/railway.json, **/railway.toml | railway up, railway deploy, railway-deploy |
      | Fly.io | | | fly.toml, **/fly.toml | superfly/, flyctl deploy, fly deploy |
      | Koyeb | | | | koyeb |
      | Dokku | | | | dokku |
      | CapRover | | | captain-definition, **/captain-definition | caprover |
      | Elastic Beanstalk | | | Dockerrun.aws.json, **/Dockerrun.aws.json, .ebextensions/*.config, **/.ebextensions/*.config | eb deploy, elasticbeanstalk, beanstalk-deploy |
      | Amplify | | | amplify.yml, amplify.yaml, **/amplify.yml, **/amplify.yaml | aws amplify |
      | App Runner | | | apprunner.yaml, apprunner.yml, **/apprunner.yaml, **/apprunner.yml | aws apprunner |
      | DigitalOcean | | | .do/*.yaml, .do/*.yml, **/.do/*.yaml, **/.do/*.yml | doctl apps |
      | S3 | npm:@aws-sdk/client-s3, maven:software.amazon.awssdk:s3 | java:software.amazon.awssdk.services.s3, java:com.amazonaws.services.s3, js:@aws-sdk/client-s3 | | |
      | Apache Airflow | | py:airflow | | |
      | dbt | | | dbt_project.yml, **/dbt_project.yml | |
      | Spark | | py:pyspark, java:org.apache.spark | | |
      | Databricks | | py:databricks | databricks.yml | |
      | Snowflake | pypi:snowflake-connector-python | py:snowflake | | |
      | BigQuery | pypi:google-cloud-bigquery, npm:@google-cloud/bigquery | py:google.cloud.bigquery | | |
      | Iceberg | pypi:pyiceberg | py:pyiceberg | | |
      | Hadoop | maven:org.apache.hadoop:* | java:org.apache.hadoop | | |
      | HTML | | | *.html, **/*.html | |
      | CSS | | | *.css, **/*.css, **/*.scss | |
      | RAG | | py:langchain.retrievers, py:llama_index, py:chromadb, py:faiss | | |
    - O 이름의 배포 파일·배포 명령 칸은 '잴 수 있는지'를 정하고 근거를 적어 두는 몫이다. 작업자(B8)는 O 이름을 B5의 배포 근거로만 붙인다. 그래서 O와 다른 카테고리를 함께 가진 이름(S3)의 detect에는 다른 카테고리의 '썼다' 근거(SDK)만 둔다. 배포 글을 두면 B8이 그 글로 B에도 '썼다'를 붙인다(S3의 `aws s3 sync|cp`를 뺀 까닭이다. S3의 O는 B5가 그 명령으로 낸다). Firebase는 O가 아니므로(R30) SDK만 두고, firebase.json·`firebase deploy`는 O만 가진 `Firebase Hosting`에 둔다.
  - **잴 수 있는지(`detectable`).** 아래 넷을 모두 만족하면 참이다.
    1. categories가 있다.
    2. kind가 `ai_tool`이 아니다.
    3. kind가 `language`이거나, detect에 한 줄 이상 있다.
    4. `UNDETECTABLE`에 없다.

    `UNDETECTABLE`: 부록 A의 「모름」과, 규칙을 주지 않은 「꼬리표」다.
    - Flask, GraphQL, gRPC, FCM, DataStage, TeraStream, Athena, Deeplearning4j, vLLM, SGLang
    - Quantization, Pruning, Distillation
    - Jenkins, Tekton, GitLab CI
    - WebLogic, JEUS, Lena, NATS, Colyseus, Webhook
    - Koa, Fastify, Hono, Ktor, Flink
    - RDS, Aurora, ElastiCache, EC2, EKS, NCP
    - Unity Catalog, SQL Warehouse

    Tomcat·Tibero는 `DETECT_EXTRA`가 '썼다' 규칙을 주므로 잴 수 있다.

- [ ] **Step 1: 실패하는 시험 쓰기**(`test_defs_build.py`에 더한다).
  ```python
  MUST = {  # 이름: (kind, categories, detectable)
   'Java': ('language', ['L'], True), 'SQL': ('language', ['L', 'D'], True), 'Dart': ('language', ['L'], True),
   'Shell': ('language', ['L'], True), 'Kafka': ('mq', ['E'], True), 'RabbitMQ': ('mq', ['B'], True),
   'NATS': ('mq', ['B'], False), 'SQS': ('mq', ['B'], True), 'Redis': ('nosql', ['B', 'D'], True),
   'ElastiCache': ('nosql', ['B', 'D'], False), 'MySQL': ('rdbms', ['D'], True), 'Tibero': ('rdbms', ['D'], True),
   'RDS': ('rdbms', ['D'], False), 'Supabase': ('baas', ['D', 'F'], True), 'Firebase': ('baas', ['D', 'F'], True),
   'Firebase Hosting': ('serverless', ['O'], True),
   'Git': ('other', [], False), 'GitHub Actions': ('ci', ['O'], True), 'Jenkins': ('ci', ['O'], False),
   'GitLab CI': ('ci', ['O'], False), 'AWS': ('cloud', ['O'], True), 'S3': ('cloud', ['O', 'B'], True),
   'EC2': ('cloud', ['O'], False), 'DigitalOcean': ('cloud', ['O'], True), 'Lambda': ('serverless', ['O'], True),
   'Heroku': ('serverless', ['O'], True), 'Render': ('serverless', ['O'], True), 'Elastic Beanstalk': ('serverless', ['O'], True),
   'Dokku': ('serverless', ['O'], True), 'Docker': ('container', ['O'], True), 'Kubernetes': ('container', ['O'], True),
   'Helm': ('container', ['O'], True), 'Terraform': ('iac', ['O'], True), 'AWS CDK': ('iac', ['O'], True),
   'Spring': ('backend_framework', ['B'], True), 'Spring Boot': ('backend_framework', ['B'], True),
   'Node.js': ('backend_framework', ['B'], True), 'Flask': ('backend_framework', ['B'], False),
   'Koa': ('backend_framework', ['B'], False), 'Spring Security': ('auth', ['B'], True), 'OAuth': ('auth', ['B'], True),
   'JWT': ('auth', ['B'], True), 'HashiCorp Vault': ('other', [], False), 'Tomcat': ('was', ['B'], True),
   'WebLogic': ('was', ['B'], False), 'WebSocket': ('realtime_tech', ['B'], True), 'Webhook': ('realtime_tech', ['B'], False),
   'REST API': ('api', ['B'], True), 'GraphQL': ('api', ['B', 'F'], False), 'Swagger': ('api', ['B'], True),
   'React': ('frontend_framework', ['F'], True), 'Tanstack Query': ('frontend_framework', ['F'], True),
   'HTML': ('markup', ['F'], True), 'React Native': ('mobile_framework', ['F'], True), 'Flutter': ('mobile_framework', ['F'], True),
   'FCM': ('mobile_framework', ['F'], False), 'YouTube API': ('external_api', ['B', 'F'], False),
   'Toss Payments': ('external_api', ['B'], True), 'Apache Airflow': ('data_tool', ['E'], True),
   'dbt': ('data_tool', ['E'], True), 'DataStage': ('data_tool', ['E'], False), 'Snowflake': ('data_platform', ['E'], True),
   'Hadoop': ('data_platform', ['E'], True), 'Athena': ('data_platform', ['E'], False), 'Pandas': ('other', [], False),
   'JPA': ('orm', ['D'], True), 'Prisma': ('orm', ['D'], True), 'PyTorch': ('ml_framework', ['A'], True),
   'Deeplearning4j': ('ml_framework', ['A'], False), 'LangChain': ('llm_framework', ['A'], True),
   'RAG': ('llm_framework', ['A'], True), 'OpenAI': ('llm_api', ['A'], True), 'Chroma': ('vector_db', ['A'], True),
   'Qdrant': ('vector_db', ['A'], True), 'Milvus': ('vector_db', ['A'], True), 'Pinecone': ('vector_db', ['A'], True),
   'Weaviate': ('vector_db', ['A'], True), 'pgvector': ('vector_db', ['A'], True), 'vLLM': ('llm_serving', ['A'], False),
   'Quantization': ('ml_technique', ['A'], False),
   'Cursor': ('ai_tool', ['A'], False), 'GitHub Copilot': ('ai_tool', ['A'], False), 'Claude Code': ('ai_tool', ['A'], False),
   'JUnit': ('other', [], False), 'Phaser': ('other', [], False), 'Nginx': ('other', [], False), 'OpenCV': ('other', [], False)}
  DEPLOY_NAMES = ['AWS', 'ECS', 'Lambda', 'S3', 'Elastic Beanstalk', 'CloudFormation', 'GCP', 'Azure', 'Vercel', 'Netlify',
                  'Fly.io', 'Railway', 'Render', 'Heroku', 'Firebase Hosting', 'Cloudflare', 'Serverless Framework', 'Kubernetes',
                  'Helm', 'ArgoCD', 'Terraform', 'Pulumi', 'AWS CDK', 'Ansible', 'Dokku', 'CapRover', 'Koyeb', 'DigitalOcean',
                  'Amplify', 'App Runner', 'GitHub Actions', 'Docker']   # B5·B8이 배포 근거에서 내는 이름(R30 Firebase Hosting, R38 AWS CDK)
  def test_must_table(self):
      self.assertEqual({n: (t['kind'], t['categories'], t['detectable']) for n, t in self.d.techs.items() if n in MUST}, MUST)
      self.assertTrue(self.d.techs['JUnit']['qsh'])
  def test_deploy_target_names(self):   # 배포 대상 이름은 모두 O 기술이고 잴 수 있다(줄이 그 이름의 O 근거만 씀)
      for n in DEPLOY_NAMES:
          self.assertEqual(self.d.canonical(n), n, n)
          self.assertIn('O', self.d.techs[n]['categories'], n); self.assertTrue(self.d.techs[n]['detectable'], n)
  def test_o_detect_does_not_leak_into_other_categories(self):   # S3·Firebase의 detect에는 배포 파일·명령이 없다
      for n in ('S3', 'Firebase'):
          self.assertEqual((self.d.techs[n]['detect']['files'], self.d.techs[n]['detect']['configs']), ([], []), n)
      self.assertTrue({'npm:firebase', 'pub:firebase_core'} <= set(self.d.techs['Firebase']['detect']['deps']))
      self.assertIn('java:com.google.firebase', self.d.techs['Firebase']['detect']['imports'])
      self.assertNotIn('O', self.d.techs['Firebase']['categories'])                     # R30: 'Firebase' 줄에는 O 축이 없다
      h = self.d.techs['Firebase Hosting']['detect']                                      # 배포 글은 O만 가진 이름에
      self.assertEqual((h['deps'], h['imports'], h['files'], h['configs']),
                       ([], [], ['**/firebase.json', 'firebase.json'], ['firebase deploy']))
  def test_vector_db_detect(self):
      want = {'Chroma': 'py:chromadb', 'Qdrant': 'py:qdrant_client', 'Milvus': 'py:pymilvus', 'Pinecone': 'py:pinecone',
              'Weaviate': 'py:weaviate', 'pgvector': 'py:pgvector'}
      for n, imp in want.items(): self.assertIn(imp, self.d.techs[n]['detect']['imports'], n)
  def test_lvdict_names_all_mapped(self):
      mod = defs_build.load_lv_dict(); names = defs_build.lv_dict_names(mod)
      self.assertEqual(len(names), 241); self.assertEqual(set(defs_build.LVDICT_NAME_MAP), names)
      for v in defs_build.LVDICT_NAME_MAP.values():
          self.assertTrue(v is None or v in self.d.techs, v)
  def test_lvdict_spec_names(self):
      m = defs_build.LVDICT_NAME_MAP
      self.assertEqual([m['OpenAI API'], m['Anthropic API'], m['AWS SQS'], m['SQL Server'], m['TanStack Query']],
                       ['OpenAI', 'Anthropic', 'SQS', 'MS-SQL', 'Tanstack Query'])
      for k in ('AWS SDK', 'Azure', 'Google Cloud', '벡터 DB', '상태 관리', 'Lombok'): self.assertIsNone(m[k], k)
  def test_detect_from_lv_dict_and_extra(self):
      t = self.d.techs
      self.assertTrue({'java:org.springframework.kafka', 'java:org.apache.kafka'} <= set(t['Kafka']['detect']['imports']))
      self.assertTrue({'npm:react', 'npm:react-dom'} <= set(t['React']['detect']['deps']))
      self.assertIn('py:langchain', t['LangChain']['detect']['imports']); self.assertIn('npm:@supabase/', t['Supabase']['detect']['deps'])
      self.assertTrue({'js:react-native', 'js:react-native-*'} <= set(t['React Native']['detect']['imports']))
      self.assertTrue({'Dockerfile', '**/Dockerfile'} <= set(t['Docker']['detect']['files']))
      self.assertEqual(t['GitHub Actions']['detect']['files'], ['.github/workflows/*.yaml', '.github/workflows/*.yml'])
      self.assertIn('jdbc:mysql:', t['MySQL']['detect']['configs']); self.assertEqual(t['AWS']['detect']['imports'], [])
      self.assertIn('pub:flutter', t['Flutter']['detect']['deps']); self.assertIn('pub:supabase_flutter', t['Supabase']['detect']['imports'])
  def test_aliases(self):   # (글, 정규 이름) 표 전부 self.d.canonical(글) == 이름
      # 스프링 부트→Spring Boot, 스프링→Spring, 자바→Java, Java Script→JavaScript, 자바 스크립트→JavaScript, 코틀린→Kotlin,
      # 파이썬→Python, 타입스크립트→TypeScript, 노드JS→Node.js, 장고→Django, 리액트→React, React.js→React,
      # 리액트 네이티브→React Native, 마이바티스→MyBatis, 스프링 시큐리티→Spring Security, 스프링 배치→Spring Batch,
      # 포스트그레스→PostgreSQL, 오라클→Oracle, 몽고DB→MongoDB, 레디스→Redis, 엘라스틱서치→Elasticsearch,
      # OpenSearch→Elasticsearch, 카프카→Kafka, 도커→Docker, k8s→Kubernetes, 쿠버네티스→Kubernetes, 젠킨스→Jenkins,
      # 테라폼→Terraform, 아마존 웹 서비스→AWS, Google Cloud→GCP, 애저→Azure, 리눅스→Linux, 깃허브→GitHub,
      # 웹 소켓→WebSocket, Socket.IO→WebSocket, 프로메테우스→Prometheus, 그라파나→Grafana, 서블릿→Servlet,
      # 랭체인→LangChain, 파이토치→PyTorch, 텐서플로→TensorFlow, 닷넷→C#, 플러터→Flutter, 파이어베이스→Firebase,
      # Firebase 호스팅→Firebase Hosting, 파이어베이스 호스팅→Firebase Hosting, CDK→AWS CDK,
      # 지라→Jira, 토스페이먼츠→Toss Payments, Airflow→Apache Airflow, OpenAI API→OpenAI, Claude API→Anthropic,
      # Copilot→GitHub Copilot, AWS Lambda→Lambda, Bash→Shell, Render.com→Render, 헤로쿠→Heroku,
      # AWS Elastic Beanstalk→Elastic Beanstalk, AWS Amplify→Amplify, AppRunner→App Runner, 디지털오션→DigitalOcean
  def test_false_positive_fixes(self):
      for w in ('노드', '뷰', '깃', '네스트', 'Reactive'): self.assertIsNone(self.d.canonical(w), w)
      for kind, w in self.seed['exclude_words']: self.assertIsNone(self.d.canonical(w), w)   # 모델 이름·기술 아님·일반 낱말
      self.assertIn('Cursor', self.d.techs['Cursor']['caseSensitive']); self.assertIn('Lambda', self.d.techs['Lambda']['noScan'])
      self.assertIn('Render', self.d.techs['Render']['noScan'])
  def test_undetectable_have_categories(self):   # Review Focus 2(정의 쪽): 잴 수 없는 이름은 categories가 있고 detectable False
      for n in defs_build.UNDETECTABLE:
          self.assertTrue(self.d.techs[n]['categories'], n); self.assertFalse(self.d.techs[n]['detectable'], n)
  def test_languages(self):
      self.assertEqual(set(self.d.languages()) >= {'Java', 'Kotlin', 'Python', 'JavaScript', 'TypeScript', 'Go', 'C', 'C++', 'C#',
          'Swift', 'Dart', 'Ruby', 'PHP', 'Rust', 'Scala', 'Objective-C', 'SQL', 'Shell', 'PowerShell', 'R', 'Lua', 'Groovy',
          'Cuda', 'F#'}, True)
      self.assertTrue(all(self.d.techs[n]['detectable'] for n in self.d.languages()))
  def test_ai_tools_never_detectable(self):   # kind ai_tool은 모두 categories ['A'], detectable False
  def test_committed_file_matches_build(self):   # A3 시험을 바꿈: source의 두 해시가 지금 파일과 같을 때만 비교
      # 다르면 self.skipTest('팀 사전이나 lv_dict가 바뀜: python3 -I lv-stat/service/defs_build.py로 다시 만들고 DICT_VERSION을 올린다')
  def test_build_is_deterministic(self):   # dump(build()) 두 번이 같음
  ```
- [ ] **Step 2: 돌려서 실패 확인.** `python3 -m unittest discover -s lv-stat/service/tests -p 'test_defs_build.py' -v` → FAIL(`AttributeError: module 'defs_build' has no attribute 'load_lv_dict'` 등).
- [ ] **Step 3: 구현.** 표를 더하고 다시 만든다(`python3 -I lv-stat/service/defs_build.py`). `LVDICT_NAME_MAP`은 241개를 모두 손으로 적는다. 규칙은 위와 같다.
- [ ] **Step 4: 돌려서 통과 확인.** `python3 -m unittest discover -s lv-stat/service/tests -p 'test_defs*.py' -v` → `OK`(3.10 포함). `python3 -I lv-stat/service/defs_build.py --check` → `OK`.
- [ ] **Step 5: 커밋.** `git add lv-stat/service/defs_build.py lv-stat/service/defs/techs.json lv-stat/service/tests/test_defs_build.py` 다음 `feat(lv-stat): 정의 파일 이름 표(별칭·코드 탐지·오탐 고침·잴 수 있는지)` + 끝줄.

---


### Task 9 (A5): 줄 글 훑기 (`linescan.py`)

**Files:**
- Create: `lv-stat/service/linescan.py`
- Test: `lv-stat/service/tests/test_linescan.py`. 진짜 `defs.load()`를 `setUpClass`에서 한 번 읽는다.

**Interfaces:**
- Consumes: A1 `Defs.phrases()`, A2 `lines.WS`, A4 techs.json.
- Produces:
  - `phrase_pattern(phrase: str, case_sensitive: bool) -> str`
  - `Found = namedtuple('Found', 'names kinds branches caps qsh none conflict')`. names·kinds·caps는 처음 나온 차례이고 겹치지 않는다. branches는 (갈래, 카테고리) 튜플이다.
  - `class Scanner(defs)`: `scan(text) -> Found`, `any_of(words, text) -> bool`. words 튜플마다 정규식을 한 번 만들어 둔다.
- 훑기 전 글: `WS.sub(' ', unicodedata.normalize('NFKC', text)).strip()`. 전각 글자를 반각으로 바꾼다.
- 두 번 훑는다.
  - 첫째: 기술·종류·갈래·뺄 말
  - 둘째: 능력 말

  둘을 따로 하는 까닭이 있다. 능력 말은 팀 자료가 없을 때만 쓰는데(A6), 한 번에 훑으면 쓰지 않을 긴 능력 말이 그 안의 갈래 말을 가린다.

  훑기마다 모든 말을 `(...)` 한 묶음씩 이은 정규식 하나를 만든다(`re.I`). 말은 글 길이가 긴 것부터, 같으면 글 차례로 놓는다. `finditer`로 겹치지 않게 찾고, 맞은 말은 `m.lastindex`로 안다.
- `phrase_pattern`의 판단(정확한 꼴은 시험의 두 꼴과 아래 훑기 시험이 정한다):
  - 말의 빈칸 자리는 `\s*`다(`스프링부트` = `스프링 부트`).
  - 경계는 ASCII 영문·숫자 끝에만 붙인다. 한글 끝에는 붙이지 않으므로 조사가 바로 붙어도 찾는다. 경계 글자에 `\w`를 쓰지 않는다: Python의 `\w`는 한글을 포함해 `C언어`에서 `C`를 찾지 못한다.
  - 짧은 말(2자 이하이고 ASCII 글자가 있음)은 앞뒤 경계가 더 넓다(`R&D`·`C#`·`C++`·`B2C`를 가림). 긴 말 뒤에는 판 숫자(`Python3`·`Vue3`)를 허용한다.

- [ ] **Step 1: 실패하는 시험 쓰기.** `n = lambda t: self.s.scan(t).names`.
  ```python
  def test_java_vs_javascript(self):
      self.assertEqual(n('Java/JavaScript 개발'), ['Java', 'JavaScript'])
      self.assertEqual(n('자바스크립트와 자바'), ['JavaScript', 'Java'])
      self.assertEqual(n('Java Script 경험'), ['JavaScript'])
  def test_c_family(self):
      self.assertEqual(n('C/C++ 및 C# 경험'), ['C', 'C++', 'C#']); self.assertEqual(n('Objective-C 앱'), ['Objective-C'])
      self.assertEqual(n('B2C 서비스'), []); self.assertEqual(n('C언어 경험'), ['C'])
  def test_go_and_r_case(self):
      self.assertEqual(n('Go 언어 개발'), ['Go']); self.assertEqual(n('go to market 전략'), [])
      self.assertEqual(n('Golang 서버'), ['Go']); self.assertEqual(n('Google 서비스'), [])
      self.assertEqual(n('R&D 경험'), []); self.assertEqual(n('R 언어 통계'), ['R'])
  def test_version_suffix(self):
      self.assertEqual(n('Python3, Vue3 개발'), ['Python', 'Vue'])
  def test_react_and_spring(self):
      self.assertEqual(n('Reactive 프로그래밍'), [])                     # 오탐 고침
      self.assertEqual(n('React.js와 React Native'), ['React', 'React Native'])
      self.assertEqual(n('리액트 네이티브 앱'), ['React Native'])
      self.assertEqual(n('Spring, Spring Boot, Spring Security'), ['Spring', 'Spring Boot', 'Spring Security'])
      self.assertEqual(n('스프링부트를 이용한 개발'), ['Spring Boot']); self.assertEqual(n('Spring   Boot'), ['Spring Boot'])
  def test_cursor_node_lambda_render_fixes(self):
      self.assertEqual(self.s.scan('커서 기반 페이지네이션'), Found([], [], [], [], False, False, False))
      self.assertEqual(n('cursor 기반 페이징'), [])
      f = self.s.scan('Cursor, Copilot 등 AI 코딩 도구 활용')
      self.assertEqual((f.names, f.kinds), (['Cursor', 'GitHub Copilot'], ['ai_tool']))
      self.assertEqual(n('쿠버네티스 노드 관리'), ['Kubernetes']); self.assertEqual(n('Java 8 Lambda와 Stream'), ['Java'])
      f = self.s.scan('AWS Lambda 기반 서버리스'); self.assertEqual((f.names, f.kinds), (['Lambda'], ['serverless']))
      self.assertEqual(n('React 컴포넌트 render 최적화'), ['React'])       # 'Render'는 noScan
      self.assertEqual(n('Render.com, Heroku 배포'), ['Render', 'Heroku'])
  def test_firebase_and_hosting(self):   # R30: 긴 이름이 먼저 맞음
      self.assertEqual(n('Firebase Hosting과 Firebase 인증'), ['Firebase Hosting', 'Firebase'])
  def test_model_names_are_not_names(self):
      f = self.s.scan('GPT-4, Claude 등 LLM 활용'); self.assertEqual((f.names, f.branches), ([], [('llm', 'A')]))
      self.assertEqual(n('OpenAI API 연동'), ['OpenAI'])
  def test_sql_family(self):
      f = self.s.scan('NoSQL(MongoDB, Redis) 경험'); self.assertEqual((f.names, f.kinds), (['MongoDB', 'Redis'], ['nosql']))
      f = self.s.scan('MySQL 등 관계형 DB'); self.assertEqual((f.names, f.kinds), (['MySQL'], ['rdbms']))
      self.assertEqual(n('PL/SQL 작성'), ['SQL'])
      f = self.s.scan('SQLD 자격증'); self.assertEqual((f.names, f.conflict), ([], True))
  def test_fullwidth(self): self.assertEqual(n('ＪＡＶＡ 개발'), ['Java'])
  def test_exclusion_signals(self):
      self.assertTrue(self.s.scan('TDD 기반 테스트 코드 작성').qsh); self.assertTrue(self.s.scan('관련 분야 경력 3년 이상').none)
      f = self.s.scan('AWS 자격증 보유'); self.assertEqual((f.names, f.conflict), (['AWS'], True))
  def test_branches_and_caps(self):
      self.assertEqual(self.s.scan('비동기 처리 시스템').branches, [('async', 'B')])
      self.assertEqual(self.s.scan('데이터 레이크 구축').branches, [('dataplatform', 'E')])
      self.assertEqual(self.s.scan('지도 API 연동').branches, [('external', 'F')])
      f = self.s.scan('외부 API 연동'); self.assertEqual((f.branches, f.caps), ([('external', 'B')], ['외부 플랫폼 연동']))
      self.assertEqual(self.s.scan('백엔드 개발 경험').caps, ['백엔드 개발'])
      self.assertEqual(self.s.scan('Backend 개발').caps, ['백엔드 개발'])
      self.assertEqual(self.s.scan('형상 관리 경험').caps, ['버전 관리'])
  def test_any_of(self):
      self.assertTrue(self.s.any_of(['화면', 'UI'], 'UI 화면에서 API 연동')); self.assertFalse(self.s.any_of(['화면'], 'API 설계'))
  def test_phrase_pattern_shapes(self):
      self.assertEqual(linescan.phrase_pattern('Go', True), r'(?-i:(?<![A-Za-z0-9_&-])Go(?![A-Za-z0-9_#+&-]))')
      self.assertEqual(linescan.phrase_pattern('스프링 부트', False), r'(?:스프링\s*부트)')
  ```
- [ ] **Step 2: 돌려서 실패 확인.** `python3 -m unittest discover -s lv-stat/service/tests -p 'test_linescan.py' -v` → FAIL(`No module named 'linescan'`).
- [ ] **Step 3: 구현.** 시그니처와 위 판단대로 쓴다. 맞지 않는 줄이 있으면 A4 표(별칭·`NO_SCAN`·말)를 고쳐 다시 만든다. 훑기 규칙에 계정별·줄별 예외를 넣지 않는다.
- [ ] **Step 4: 돌려서 통과 확인.** 같은 명령 → `OK`(3.10 포함).
- [ ] **Step 5: 커밋.** `git add lv-stat/service/linescan.py lv-stat/service/tests/test_linescan.py`(정의 표를 고쳤으면 `defs_build.py`와 `defs/techs.json`도) 다음 `feat(lv-stat): 공고 줄 글 훑기(이름·종류·갈래·뺄 말)` + 끝줄.

---


### Task 10 (A6): 규칙으로 줄 분류 (`classify.py`)

**Files:**
- Create: `lv-stat/service/classify.py`
- Test: `lv-stat/service/tests/test_classify.py`. 진짜 정의를 쓴다. Review Focus 2의 줄 쪽 시험(`test_undetectable_name_kept`)이 여기 있다.

**Interfaces:**
- Consumes: A1 `Defs`, `CODES`, `BRANCHES`. A5 `Scanner`.
- Produces:
  - `RULES_VERSION = '2026-11-28.1'`. 규칙이나 LLM 지시문이 바뀌면 올린다.
  - `RELATION = {'예시': 'example', '택1': 'choose', '모두': 'all', '능력만': 'none'}`. 그 밖의 값과 팀 관계가 없는 이름은 `none`이다.
  - `OTHER_CAP = '기타'`
  - `map_version(defs) -> str`: `f'{defs.dict_version}/{RULES_VERSION}'`.
  - `@dataclass class Parts`: `categories: set`, `names: dict`(이름 → 관계), `kinds: set`, `branches: set`, `ai: bool`, `qsh: bool`, `none: bool`. `add_names(names, relation)`, `merge_in(other)`(제자리 합집합), `merge(other) -> Parts`(새 합집합). 이름이 겹치면 `example`이 이기고, 아니면 먼저 들어온 관계를 둔다.
  - `finish(parts, defs, source) -> dict`: 돌려주는 칸은 `status reason categories names kinds branches aiTool source`다.
  - `Decision = namedtuple('Decision', 'fields ask unknown')`
  - `class Rules(defs, scanner=None)`: `decide(text, requirements) -> Decision`. requirements는 백엔드 상세의 `requirements[]` 모양이다: `{capabilityName, relation, otherName, techs: [{techName, writtenName}]}`.
  - `from_llm(result, defs, rule_fields=None) -> tuple[dict, int]`: (fields, 정의에 없는 이름 수)를 돌려준다.
- **`finish`.**
  1. 카테고리를 모은다: parts.categories ∪ 이름들의 categories ∪ kinds·branches의 카테고리 ∪ (ai면 A). CODES 안의 것만 남긴다.
  2. 신호를 더한다. kind가 `ai_tool`인 이름이 있으면 ai다. categories가 빈 이름은 qsh 기술이면 qsh, 아니면 none 신호다.
  3. 이름 칸을 만든다. 이름마다 자기 categories ∩ 줄 카테고리에 한 칸씩 둔다. kind가 `language`인 이름은 줄의 모든 카테고리에 한 칸씩 둔다(줄 규칙 5: 언어도 이름이다).
  4. kind가 `ai_tool`인 종류 칸은 쓰지 않는다. aiTool 참으로 대신한다.
  5. 상태를 정한다: 카테고리가 있으면 `mapped`, 아니고 qsh면 `excluded/qsh`, 아니고 none이면 `excluded/none`, 아니면 `undecided`. `mapped`가 아니면 categories·names·kinds·branches는 []이고 aiTool은 거짓이다.
  6. names는 (이름 casefold, CODES 차례)로 정렬한다. kinds는 (종류, CODES 차례), branches는 (BRANCHES 차례, CODES 차례)로 정렬한다.
- **`decide`**(테스트만으로 정해지지 않는 차례):
  ```python
  def decide(self, text, requirements):
      p, fallback, ask, unknown, team = Parts(), Parts(), False, 0, False
      for req in requirements or ():
          cap = self.defs.capabilities.get(req.get('capabilityName'))
          rel = RELATION.get(req.get('relation'), 'none')
          names, unresolved = [], 0
          for t in req.get('techs') or ():
              n = self.defs.canonical(t.get('techName') or '') or self.defs.canonical(t.get('writtenName') or '')
              names.append(n) if n else None; unresolved += not n
          unknown += unresolved + (cap is None)
          if cap is None or cap['name'] == OTHER_CAP:       # 쓸 수 있는 팀 자료가 아님
              p.add_names(names, rel); continue
          team = True
          if names:                                          # 기술이 정함. 능력의 갈래는 그 카테고리가 있을 때만
              p.add_names(names, rel); p.ai |= cap['aiTool']
              if cap['branch']:
                  row = self.defs.branch_default(cap['branch'])
                  if row['category'] in self.defs.categories_of(names): p.branches.add((row['name'], row['category']))
              continue
          hit_parts, hit_ask = self._apply(cap, text, kinds=not unresolved)
          (fallback if hit_ask else p).merge_in(hit_parts); ask |= hit_ask
      f = self.scanner.scan(text)
      p.add_names(f.names, 'none'); p.kinds |= kind_pairs(f.kinds); p.branches |= set(f.branches)
      p.qsh |= f.qsh; p.none |= f.none or f.conflict
      if not team:                                            # 팀 자료가 없는 줄만 능력 말을 쓴다
          for name in f.caps:
              hit_parts, hit_ask = self._apply(self.defs.capabilities[name], text, kinds=True)
              (fallback if hit_ask else p).merge_in(hit_parts); ask |= hit_ask
      fields = finish(p.merge(fallback), self.defs, 'team' if team else 'rule')
      ask = ask or fields['status'] == 'undecided' or (f.conflict and bool(fields['categories']))
      return Decision(fields, ask, unknown)
  ```
  - `_apply(cap, text, kinds) -> (Parts, ask)`: `cap['when']`에서 첫째로 맞는 줄(`scanner.any_of(row['words'], text)`)을 쓴다.
    - 맞은 줄이 `ask`이면 (그 줄의 apply·qsh로 만든 몫, True)다. 이 몫이 LLM을 쓸 수 없을 때의 대체 답이다(부록 A 5·20·48번: 화면 말 → [F]).
    - `ask`가 아니면 (그 줄의 apply·qsh로 만든 몫, False)다.
    - 맞는 줄이 없으면 (능력의 apply·qsh로 만든 몫, False)다.
  - 몫 만들기(apply, qsh): categories = apply. `kinds`가 참이고 cap kind가 있으면 kind의 categories ∩ apply마다 종류 칸을 둔다. branch가 있으면 apply의 카테고리 c마다 `branch_row(branch, c)`가 있을 때 그 갈래 칸을 둔다(48번의 F 대체 답은 external/F). ai = aiTool, qsh = qsh.
  - apply가 비고 qsh도 아니면 none 신호다.
  - `kind_pairs`: 종류마다 그 kind의 categories와 짝을 짓는다. `ai_tool`이면 ai를 참으로 한다.
- **LLM에 보내는 줄(ask)** 셋:
  1. 아무것도 정하지 못한 줄(undecided)
  2. 화면 말 때문에 B·F를 고르지 못한 능력(5·20·48)
  3. 자격증 말과 카테고리가 같이 있는 줄
  - 2·3은 `fields`에 규칙의 가장 나은 답(대체 답)이 있다. LLM을 쓸 수 없으면 그것을 쓴다(A9).
- **`from_llm`**:
  - categories(∩ CODES), names(`canonical`, 없으면 셈), kinds(categories가 있는 종류만), branches(정의에 있는 짝만), aiTool, exclude(`qsh`·`none`이면 그 신호)로 몫을 만든다. exclude가 `no`인데 아무것도 없으면 none 신호다.
  - 그 몫에 카테고리가 있으면 `rule_fields`의 이름을 더한다(규칙이 찾은 이름은 확실하다). 그다음 `finish(…, 'llm')`이다.

- [ ] **Step 1: 실패하는 시험 쓰기.** `req(cap, rel, techs)`는 `{'capabilityName': cap, 'relation': rel, 'otherName': '', 'techs': [{'techName': a, 'writtenName': b} for a, b in techs]}`이다. `nm(n, k, c, r)`은 이름 칸이다.
  ```python
  def test_team_names_and_language_expansion(self):
      d = self.r.decide('Java/Spring Boot 기반 백엔드 개발 경험',
                        [req('프로그래밍 언어', '모두', [('Java', 'Java')]), req('백엔드 프레임워크', '택1', [('Spring Boot', 'Spring Boot')])])
      self.assertEqual(d, Decision({'status': 'mapped', 'reason': None, 'categories': ['L', 'B'],
          'names': [nm('Java', 'language', 'L', 'all'), nm('Java', 'language', 'B', 'all'),
                    nm('Spring Boot', 'backend_framework', 'B', 'choose')],
          'kinds': [], 'branches': [], 'aiTool': False, 'source': 'team'}, False, 0))
  def test_spec_example_aws_backend(self):   # 설계 3장 줄 규칙 2의 예
      f = self.r.decide('AWS 기반 백엔드 개발', []).fields
      self.assertEqual((f['categories'], f['names'], f['source']), (['O', 'B'], [nm('AWS', 'cloud', 'O', 'none')], 'rule'))
  def test_example_relation_and_kind(self):
      f = self.r.decide('MySQL 등 관계형 DB 경험', [req('관계형 DB', '예시', [('MySQL', 'MySQL')])]).fields
      self.assertEqual((f['categories'], f['names'], f['kinds']),
                       (['D'], [nm('MySQL', 'rdbms', 'D', 'example')], [{'kind': 'rdbms', 'category': 'D'}]))
  def test_kafka_is_e_only(self):
      self.assertEqual(self.r.decide('Kafka 기반 메시지 처리', [req('메시지 브로커', '모두', [('Kafka', 'Kafka')])]).fields['categories'], ['E'])
  def test_abstract_mq_kind(self):
      f = self.r.decide('메시지 큐 사용 경험', [req('메시지 브로커', '능력만', [])]).fields
      self.assertEqual((f['categories'], f['kinds']), (['B', 'E'], [{'kind': 'mq', 'category': 'B'}, {'kind': 'mq', 'category': 'E'}]))
  def test_redis_two_categories(self):
      f = self.r.decide('Redis 캐시 경험', []).fields
      self.assertEqual((f['categories'], f['names']), (['B', 'D'], [nm('Redis', 'nosql', 'B', 'none'), nm('Redis', 'nosql', 'D', 'none')]))
  def test_firebase_is_d_f_and_hosting_is_o(self):   # R30: 'Firebase'만 적힌 줄은 D·F 축, 배포는 Firebase Hosting(O)
      f = self.r.decide('Firebase 사용 경험', []).fields
      self.assertEqual((f['categories'], f['names']),
                       (['D', 'F'], [nm('Firebase', 'baas', 'D', 'none'), nm('Firebase', 'baas', 'F', 'none')]))
      f = self.r.decide('Firebase Hosting 사용 경험', []).fields
      self.assertEqual((f['categories'], f['names']), (['O'], [nm('Firebase Hosting', 'serverless', 'O', 'none')]))
  def test_branch_line(self):
      f = self.r.decide('LLM 기반 서비스 개발 경험', [req('LLM 응용', '능력만', [])]).fields
      self.assertEqual((f['categories'], f['branches']), (['A'], [{'branch': 'llm', 'category': 'A'}]))
  def test_async_only_with_words(self):
      e = self.r.decide('이벤트 기반 아키텍처 이해', [req('이벤트 기반 아키텍처', '능력만', [])]).fields
      self.assertEqual((e['status'], e['reason'], e['source']), ('excluded', 'none', 'team'))
      m = self.r.decide('비동기 처리 시스템 개발', [req('이벤트 기반 아키텍처', '능력만', [])]).fields
      self.assertEqual((m['categories'], m['branches']), (['B'], [{'branch': 'async', 'category': 'B'}]))
  def test_security_general_vs_auth(self):
      self.assertEqual(self.r.decide('시큐어 코딩 경험', [req('보안·인증', '능력만', [])]).fields['reason'], 'qsh')
      self.assertEqual(self.r.decide('로그인·인증 기능 구현', [req('보안·인증', '능력만', [])]).fields['categories'], ['B'])
      self.assertEqual(self.r.decide('Spring Security 경험', [req('보안·인증', '모두', [('Spring Security', 'Spring Security')])])
                       .fields['names'], [nm('Spring Security', 'auth', 'B', 'all')])
  def test_screen_ambiguity_asks_with_fallback(self):   # 대체 답은 when 줄의 apply(부록 A 5번 → F)
      d = self.r.decide('프론트엔드 화면과 API 연동 경험', [req('API 설계', '능력만', [])])
      self.assertEqual((d.ask, d.fields['status'], d.fields['categories']), (True, 'mapped', ['F']))
  def test_screen_fallback_for_external_and_bi(self):   # 부록 A 48·20번
      d = self.r.decide('앱 화면에서 외부 연동 구현', [req('외부 플랫폼 연동', '능력만', [])])
      self.assertEqual((d.ask, d.fields['categories'], d.fields['branches']), (True, ['F'], [{'branch': 'external', 'category': 'F'}]))
      d = self.r.decide('대시보드 화면 개발', [req('BI·시각화', '능력만', [])])
      self.assertEqual((d.ask, d.fields['categories']), (True, ['F']))
  def test_no_decision_asks_without_fallback(self):
      d = self.r.decide('가나다라 마바사 아자차', [])
      self.assertEqual((d.ask, d.fields['status'], d.fields['source']), (True, 'undecided', 'rule'))
  def test_exclusions(self):
      self.assertEqual(self.r.decide('관련 분야 경력 3년 이상', []).fields['reason'], 'none')
      self.assertEqual(self.r.decide('TDD 기반 테스트 코드 작성 경험', []).fields['reason'], 'qsh')
      self.assertEqual(self.r.decide('Jest 테스트 작성', [req('테스트 자동화', '모두', [('Jest', 'Jest')])]).fields['reason'], 'qsh')
      d = self.r.decide('Git을 이용한 협업', [req('버전 관리', '모두', [('Git', 'Git')])])
      self.assertEqual((d.ask, d.fields['reason'], d.fields['source']), (False, 'none', 'team'))
  def test_conflict_words_ask(self):
      d = self.r.decide('AWS 자격증 보유자 우대', [])
      self.assertEqual((d.ask, d.fields['categories']), (True, ['O']))
  def test_ai_tool_line(self):
      f = self.r.decide('Cursor, Copilot 등 AI 코딩 도구 활용 경험', [req('AI 코딩 도구', '능력만', [])]).fields
      self.assertEqual((f['categories'], f['aiTool'], f['kinds'], [x['name'] for x in f['names']]),
                       (['A'], True, [], ['Cursor', 'GitHub Copilot']))
  def test_unknown_team_tech(self):
      d = self.r.decide('XyzFramework 경험', [req('백엔드 프레임워크', '모두', [(None, 'XyzFramework')])])
      self.assertEqual((d.fields['categories'], d.fields['kinds'], d.unknown), (['B'], [], 1))
  def test_undetectable_name_kept(self):   # Review Focus 2: 잴 수 없는 이름도 줄 기록에 남아 웹이 '모름'을 낸다
      f = self.r.decide('Flask 기반 API 개발', [req('백엔드 프레임워크', '모두', [('Flask', 'Flask')])]).fields
      self.assertEqual(f['names'], [nm('Flask', 'backend_framework', 'B', 'all')])
  def test_example_wins_over_other_relation(self):   # 두 요건에 같은 이름: 예시 + 모두 → example
  def test_from_llm(self):
      res = {'categories': ['B'], 'names': ['spring boot', 'Unknown X'], 'kinds': ['rdbms'],
             'branches': [{'branch': 'external', 'category': 'F'}], 'aiTool': False, 'exclude': 'no'}
      f, unk = classify.from_llm(res, self.d)
      self.assertEqual((f['categories'], f['names'], f['kinds'], f['branches'], f['source'], unk),
          (['B', 'D', 'F'], [nm('Spring Boot', 'backend_framework', 'B', 'none')], [{'kind': 'rdbms', 'category': 'D'}],
           [{'branch': 'external', 'category': 'F'}], 'llm', 1))
      empty = {'categories': [], 'names': [], 'kinds': [], 'branches': [], 'aiTool': False}
      self.assertEqual(classify.from_llm({**empty, 'exclude': 'qsh'}, self.d)[0]['reason'], 'qsh')
      self.assertEqual(classify.from_llm({**empty, 'exclude': 'no'}, self.d)[0]['reason'], 'none')
  def test_map_version(self): self.assertEqual(classify.map_version(self.d), self.d.dict_version + '/2026-11-28.1')
  ```
- [ ] **Step 2: 돌려서 실패 확인.** `python3 -m unittest discover -s lv-stat/service/tests -p 'test_classify.py' -v` → FAIL(`No module named 'classify'`).
- [ ] **Step 3: 구현.** 위 차례와 시그니처대로 쓴다.
- [ ] **Step 4: 돌려서 통과 확인.** 같은 명령 → `OK`(3.10 포함).
- [ ] **Step 5: 커밋.** `git add lv-stat/service/classify.py lv-stat/service/tests/test_classify.py` 다음 `feat(lv-stat): 규칙으로 공고 줄 분류` + 끝줄.

---


### Task 11 (A7): LLM으로 남은 줄 분류 (`llm.py`)

**Files:**
- Create: `lv-stat/service/llm.py`. `anthropic`을 쓰는 단 하나의 모듈이다. `open_llm` 안에서 불러온다.
- Test: `lv-stat/service/tests/test_classify_llm.py`. 가짜 client만 쓰고 네트워크는 쓰지 않는다. 이름이 `test_llm`으로 시작하지 않는다(진짜 SDK 시험은 A11의 `test_llm_*.py`). Review Focus 4의 시험(`test_switch_and_key_checked_before_import`, `test_cap_never_exceeded`)이 여기 있다.

**Interfaces:**
- Consumes: A1 `Defs`, `CODES`, `BRANCHES`. A2 `write_json`, `UNAVAILABLE`, `FAILED`.
- Produces(A9는 `open_llm`·`BATCH`, A11은 `open_llm`·`schema`·`build_system`·`cost_usd`·`call_bound_usd`와 상수를 쓴다):
  - 상수:
    - 모델(2026-11-28 사용자 결정): `SONNET = 'claude-sonnet-5-5'`, `HAIKU = 'claude-haiku-5-5'`, `SONNET_UNTIL_USD = 5.0`, `CAP_USD = 10.0`
    - 값(claude-api 표 2026-11-03, 100만 토큰당 입력/출력): `PRICES = {SONNET: (2.00, 10.00), HAIKU: (0.10, 0.50)}`, `LONG_PRICES = {HAIKU: (0.50, 2.50)}`, `LONG_PROMPT = 100_000`. Haiku는 프롬프트가 100K 토큰을 넘으면 긴 값이다. Sonnet 5.5에는 긴 프롬프트 값이 없다.
    - 캐시 배수(R32. claude-api 스킬 `shared/prompt-caching.md`의 Economics와 `shared/model-migration.md`의 Sonnet 5.5·Haiku 5.5 값표, 2026-11-28에 읽음): `CACHE_WRITE_X = 1.25`(5분 캐시 쓰기, 두 모델), `CACHE_READ_X = {SONNET: 0.05, HAIKU: 0.1}`(Sonnet 5.5 읽기 $0.10. Haiku 5.5는 그 값표 입력 값의 0.1배). 배수는 그 값표(Haiku 긴 값 포함)의 입력 값에 곱한다. 1시간 캐시는 쓰지 않는다. 구현자는 스킬의 그 줄을 다시 읽고, 이 수와 다르면 멈추고 알린다(숫자를 지어내지 않는다).
    - 「Claude 임시값」: `EFFORT = 'low'`, `BATCH = 20`, `MAX_TOKENS = 8000`, `RETRIES = 3`, `TIMEOUT_S = 120`, `FRAME_BYTES = 2000`(메시지 틀·구조화 출력 덧붙임의 위 한도), 추정 상수 `BYTES_PER_TOKEN = 2`, `LINE_TOKENS = 60`, `OUT_TOKENS_PER_LINE = 150`. 그리고 `SCHEMA_SPEND = 'lv-stat-spend/1'`.
  - `cost_usd(model, input_tokens, output_tokens, cache_write_tokens=0, cache_read_tokens=0) -> float`: 모델은 같은 이름이거나 `이름-`으로 시작하는 이름(날짜 붙은 판)으로 찾는다. 모르는 이름은 가장 비싼 값(Sonnet 값과 배수)으로 센다. Haiku는 프롬프트(= input + cache_write + cache_read 토큰. `input_tokens`는 캐시 밖 나머지다)가 `LONG_PROMPT`를 넘으면 긴 값이다. 값 = (input × 입력 + cache_write × 입력 × `CACHE_WRITE_X` + cache_read × 입력 × `CACHE_READ_X` + output × 출력) / 10^6.
  - `call_bound_usd(model, prompt_bytes) -> float` = `cost_usd(model, 0, MAX_TOKENS, cache_write_tokens=prompt_bytes)`. 토큰 하나는 1바이트 이상이고, 입력 토큰 값 중 캐시 쓰기가 가장 비싸며(1.25배), 출력(thinking 포함)은 `MAX_TOKENS` 이하이므로 한 번 부를 때의 비용 상한이다(R32: 모델 고르기 상한에 캐시 값이 든다).
  - `pick_model(spent, prompt_bytes, haiku_only=False) -> str | None`: `spent + call_bound_usd(SONNET, b) <= SONNET_UNTIL_USD`이면(haiku_only가 아닐 때) SONNET, 아니고 `spent + call_bound_usd(HAIKU, b) <= CAP_USD`이면 HAIKU, 둘 다 아니면 None.
  - `fixed_bytes(defs) -> int`: 지시문과 스키마 JSON의 UTF-8 바이트 수 합.
  - `estimate_usd(n_lines, fixed_bytes, spent=0.0) -> float`: `BATCH`줄씩(끝은 남은 줄) 묶음마다 `cost_usd(모델, 200 + k × LINE_TOKENS, k × OUT_TOKENS_PER_LINE, cache_write_tokens=fixed_bytes / BYTES_PER_TOKEN)`로 추정한다. 고정 몫(지시문·스키마)은 캐시를 늘 못 읽는다고 보고 묶음마다 캐시 쓰기 값으로 센다(실제로는 5분 안의 다음 묶음이 읽기 값을 내므로 추정이 실제보다 크다). 모델은 같은 두 모델 규칙으로 고르되 상한 대신 추정 비용으로 본다. `CAP_USD`를 넘는 묶음부터는 더하지 않는다.
  - `build_system(defs) -> str`, `schema(defs) -> dict`, `user_message(items: list[tuple[int, str]]) -> str`(`'다음 줄들을 분류해 results에 id마다 하나씩 넣어라.\n' + json.dumps([{'id': i, 'text': t} ...], ensure_ascii=False)`), `parse_results(text, ids) -> dict[int, dict]`(스키마에 맞는 칸만, 모르는 id·칸이 빠진 결과는 버림).
  - `class SpendLog(path)`: `total_usd() -> float`, `add(model, input_tokens, output_tokens, day, cache_write_tokens=0, cache_read_tokens=0) -> float`(`cost_usd`로 값을 매겨 `totalUsd`·`byModel[model]`·`days[day]`에 쌓고 `calls`를 1 늘린다. 그 비용을 돌려준다), `add_timeout(model, usd, day) -> float`(답이 없는 시간 초과: 세 곳의 `timeouts`를 1 늘리고 usd를 더한다. 토큰 칸은 그대로다), `totals() -> dict`(`{calls, timeouts, inputTokens, outputTokens, cacheWriteTokens, cacheReadTokens, usd, byModel}`). 파일 0600.
  - `class Llm(client, defs, spend, sleep=time.sleep, today=<UTC 'YYYY-MM-DD'>, timeout_errors=())`: `usable`, `cause`, `prompt_bytes(items: list[tuple[int, str]]) -> int`(= `fixed_bytes + len(user_message(items).encode()) + FRAME_BYTES`), `classify(items: list[tuple[str, str]]) -> dict[str, tuple[str, object]]`(키 → `('ok', 결과)` 또는 `('cause', 원인)`), `totals() -> dict`(spend totals + `capUsd: 10`, `capReached: bool`), `estimate_usd(n_lines) -> float`(지금 누계에서). `timeout_errors`는 클라이언트 시간 초과로 볼 예외 종류다.
  - `class Unusable(cause, spend, fixed_bytes)`: 같은 모양이다. `usable` 거짓, classify는 모두 `('cause', cause)`다. `estimate_usd`도 된다(키 없이 처음 배포한 뒤 알릴 금액).
  - `open_llm(data_dir, defs, env=None, *, http_client=None, sleep=time.sleep) -> Llm | Unusable`. 예외를 내지 않는다. 차례:
    1. `env['LV_LLM_ENABLED'] != 'on'`이면 `llm_off`(LLM 스위치, 기본 꺼짐). `anthropic`을 불러오지 않는다.
    2. `ANTHROPIC_API_KEY`가 비면(공백만이어도) `no_key`. 불러오지 않는다.
    3. 불러오기에 실패하면 `no_sdk`.
    4. `pick_model(누계, fixed_bytes)`가 None이면 `cap_reached`.
    5. client는 `anthropic.Anthropic(api_key=key, max_retries=0, timeout=TIMEOUT_S)`이고, `http_client`가 있으면 그것도 넘긴다(A11 시험용). SDK가 다시 부르지 않게 하고 이 모듈이 다시 부른다. 키를 꼭 넘긴다. 그래야 디스크의 다른 자격 증명을 집지 않는다. 키 값은 어디에도 찍지 않는다. `Llm`에는 `timeout_errors=(anthropic.APITimeoutError,)`를 넘긴다(claude-api 스킬: 시간 초과면 SDK가 이 예외를 낸다).
- **요청**(두 모델 같은 모양).
  ```python
  client.messages.create(model=<pick_model이 고른 모델>, max_tokens=MAX_TOKENS,
      system=[{'type': 'text', 'text': self.system, 'cache_control': {'type': 'ephemeral'}}],
      messages=[{'role': 'user', 'content': user_message(batch)}],
      output_config={'effort': EFFORT, 'format': {'type': 'json_schema', 'schema': self.schema}})
  ```
  - 프롬프트 캐시(R32): 지시문(카테고리 정의·부록 A 능력표·이름 표)은 정의만으로 만든 고정 글이라 system 블록 하나에 두고 `cache_control: {type: 'ephemeral'}`(5분)을 붙인다. 묶음 사이가 5분 안이면 다음 묶음은 읽기 값을 낸다. 줄 글이 담긴 user 메시지와 요청 맨 위에는 캐시 표시를 두지 않는다(매번 다른 끝에 쓰면 쓰기 값만 더 낸다). 캐시는 모델마다 따로라 Haiku로 넘어가면 한 번 더 쓴다. 지시문은 최소 캐시 길이(스킬 표: Sonnet 5.5·Haiku 5.5 512토큰)보다 길다. beta 머리는 없다.
  - temperature·top_p·top_k·thinking·tool_choice·tools를 보내지 않는다. Sonnet 5.5·Haiku 5.5는 sampling 값을 바꾸면 400이고, thinking은 생략하면 adaptive다.
  - 서버 쪽 `fallbacks`(베타)를 쓰지 않는다(2026-11-28 사용자 결정: 대신 돈 모델 값으로 청구돼 비용을 미리 알 수 없다. 사용자에게 알렸다).
  - 비용은 응답의 `model`과 `usage`의 `input_tokens`·`output_tokens`·`cache_creation_input_tokens`·`cache_read_input_tokens`(없거나 None이면 0)로 기록한다.
  - 클라이언트 시간 초과(`timeout_errors`)는 답이 없어도 서버가 끝까지 처리해 청구했을 수 있다. 그래서 그 호출의 `call_bound_usd(모델, prompt_bytes)`를 `SpendLog.add_timeout`으로 누계에 더한다(R31, 보수적. 첫 안전장치는 워크스페이스 한도 $10이다). 시간 초과가 많으면 누계가 실제보다 커져 Haiku로 일찍 넘어가거나 일찍 멈출 수 있다(안전한 쪽).
  - 답은 type이 `text`인 첫 블록을 `json.loads` 한다. 앞에 thinking 블록이 올 수 있다.
- **스키마.** 칸 이름 `results`, 항목은 `{id: integer, categories: [enum CODES], names: [string], kinds: [enum: categories가 있는 종류], branches: [{branch: enum BRANCHES, category: enum CODES}], aiTool: boolean, exclude: enum ['no', 'none', 'qsh']}`이다. 모든 칸이 required이고 `additionalProperties: false`다.
- **지시문 `build_system(defs)`.** 정의만으로 만든다. 줄 글을 넣지 않으며, 같은 정의에서는 같은 글이 나온다(캐시되는 앞부분이므로 시각·실행 번호처럼 바뀌는 값을 넣지 않는다).
  ```text
  너는 채용 공고의 자격요건·우대사항 줄을 우리 카테고리에 잇는다. 줄마다 결과 하나를 JSON으로만 낸다.
  카테고리는 우리 변수가 그 줄의 핵심 뜻을 실제로 잴 때만 붙인다(좁게). 작은 조각만 닿으면 붙이지 않는다.
  - L 프로그래밍 활용: 언어별 커밋 수·바꾼 줄 수·기간
  - O 운영 배포: 서버·클라우드·PaaS로 내보낸 배포 근거(배포 워크플로·스크립트·IaC 적용·컨테이너 배포)와 그 기간
  - B 백엔드 개발: 서버 프레임워크로 만든 API의 로그인·보안, WAS 설정·백그라운드 작업, API 설계, 로그, DB 깊이
  - E 데이터 엔지니어: DAG·데이터 파이프라인(Airflow·Spark·Kafka·dbt·DW 플랫폼)과 그 기간
  - D 데이터베이스: DB 연결·테이블 설계·인덱스·트랜잭션·쿼리 튜닝, 설계 테이블 수, DB 기간
  - F 프론트엔드 앱: 웹·모바일 화면에서 서버 API 연동, 로딩·실패 처리, UI 이벤트 처리
  - A AI 기술: LLM·ML 연동, AI 기법(RAG·에이전트·학습·서빙 등), AI 기능, AI 코딩 도구
  exclude: 코드 품질·테스트, 보안 일반, 임베디드만 말하는 줄은 "qsh". 경력·학력·자격증·근무 조건·소프트 스킬처럼
  위 변수가 재지 않는 줄은 "none". 카테고리가 하나라도 있으면 "no".
  names에는 줄에 적힌 이름만 아래 이름 표의 철자 그대로 넣는다. 표에 없는 이름과 모델 이름(GPT-4·Claude·Gemini 등)은 넣지 않는다.
  kinds에는 줄이 이름 없이 종류만 말할 때 그 종류를 넣는다. branches에는 줄이 아래 갈래의 일을 말할 때만 넣는다.
  aiTool은 Cursor·Copilot 같은 AI 코딩 도구를 쓰라는 줄이면 true다. results에는 입력의 모든 id를 한 번씩 넣는다.
  ```
  이 글 다음에 정의에서 만든 네 구역을 붙인다.
  1. `능력 → 카테고리:` 능력마다 `- 이름: L, D | 없음 (갈래 llm)`.
  2. `이름 표:` 카테고리가 있는 종류마다 `- rdbms(D): MySQL, PostgreSQL, …`.
  3. `종류 말:` 종류마다 말 목록.
  4. `갈래:` 갈래 줄마다 `- llm/A: evidence — 말: …`.
- **다시 부르기**(호출 수·기다림·원인은 시험이 정한다. 아래는 시험이 정하지 못하는 판단만):
  - 부를 때마다(다시 부르기 포함) `pick_model(누계, prompt_bytes(남은 줄), haiku_only)`로 모델을 고른다. 누계에는 앞 시간 초과의 상한이 들어 있다. None이면 `cap_reached`로 멈추고(`usable` 거짓) 다음 묶음도 부르지 않는다.
  - HTTP 401·403은 `key_rejected`로 멈춘다(다음 묶음도 부르지 않음). 400·404·413·422는 다시 해도 같으므로 다시 하지 않고 `api_error`다. 그 밖(429·5xx·529·연결 끊김·시간 초과)은 2·4·8초 기다리며 `RETRIES`번까지 다시 한 뒤 `api_error`다. 시간 초과(`timeout_errors`)는 다시 하기 전에 그 호출의 상한을 `add_timeout`으로 더한다(R31).
  - 답을 받은 호출은 답이 나빠도 기록한다.
  - `stop_reason == 'refusal'`: Sonnet이 거절했으면 남은 줄을 Haiku로 한 번 더 보낸다(그 묶음은 그 뒤 Haiku만 쓰고, 다시 하기 횟수에 넣지 않는다). Haiku가 거절하면 남은 줄은 곧바로 `refusal`이다. `max_tokens`이면 `bad_output`으로 다시 한다.
  - JSON이 깨졌거나 id가 빠지면 받은 줄은 쓰고 빠진 줄만 다시 보낸다(`bad_output`).
  - 남은 줄의 원인: 쓸 수 없게 됐으면(`cap_reached`·`key_rejected`) 그 원인, 아니면 마지막 실패 원인이다.
  - 로그에는 예외 종류·HTTP 상태·몇 번째인지·모델만 남긴다. 요청·답의 글은 남기지 않는다.

- [ ] **Step 1: 실패하는 시험 쓰기.**
  - `FakeClient(replies)`: `.messages.create(**kw)`가 kw와 그때의 누계를 기록하고 답을 차례로 돌려준다. 함수면 kw로 부르고, 예외면 낸다.
  - `answer_all(model, **usage)`: user 메시지의 JSON을 읽어 모든 id에 `{'categories': ['B'], ...}`로 답하는 함수를 돌려준다(usage 칸은 reply로 넘긴다).
  - `reply(results, model=llm.SONNET, it=1000, ot=200, cw=None, cr=None, stop='end_turn')`: thinking 블록과 text 블록을 담은 `SimpleNamespace`다(`model`·`usage`·`stop_reason`·`content`). usage는 `input_tokens=it`, `output_tokens=ot`, `cache_creation_input_tokens=cw`, `cache_read_input_tokens=cr`다.
  - `FakeError(status)`: `status_code` 속성을 가진 예외다. `FakeTimeout`: 시간 초과를 흉내 내는 예외다(`status_code` 없음). `self.h`와 `fresh(preset)`의 Llm은 `timeout_errors=(FakeTimeout,)`로 만든다. `preset_spend(path, total)`: 비용 기록 파일에 누계를 써 둔다.
  ```python
  def test_request_shape(self):   # 누계 0 → Sonnet
      out = self.h.classify([(K1, '합성 줄 하나')]); kw = self.client.calls[0]
      self.assertEqual((kw['model'], kw['max_tokens']), ('claude-sonnet-5-5', 8000))
      self.assertEqual(kw['output_config'], {'effort': 'low', 'format': {'type': 'json_schema', 'schema': llm.schema(self.d)}})
      self.assertEqual(kw['system'], [{'type': 'text', 'text': llm.build_system(self.d), 'cache_control': {'type': 'ephemeral'}}])
      self.assertNotIn('합성 줄 하나', kw['system'][0]['text'])
      self.assertIsInstance(kw['messages'][0]['content'], str)                 # user 메시지에는 캐시 표시가 없다
      self.assertIn('"text": "합성 줄 하나"', kw['messages'][0]['content'])
      for k in ('temperature', 'top_p', 'top_k', 'thinking', 'tool_choice', 'tools', 'fallbacks', 'betas', 'cache_control'):
          self.assertNotIn(k, kw)
      self.assertEqual(out[K1][0], 'ok')
  def test_batches_of_20(self):   # 45줄 → 부른 묶음 크기 [20, 20, 5]
  def test_retry_three_times_then_failed(self):   # FakeError(529) 계속 → 4번 부름, sleeps [2, 4, 8], 모두 ('cause', 'api_error'), spend calls 0
  def test_bad_json_retried_and_spent(self):      # 첫 답 text 'not json'(1000/200) 다음 answer_all → ok, spend.totals()['calls'] == 2
  def test_missing_ids_retried_only(self):        # 첫 답이 id 0만 → 둘째 요청의 줄은 id 1 하나
  def test_sonnet_refusal_goes_once_to_haiku(self):
      # reply(stop='refusal', model=SONNET) 다음 answer_all(HAIKU) → 부른 모델 [sonnet, haiku], ok, sleeps [],
      # byModel 두 칸에 calls 1씩
  def test_haiku_refusal_fails_at_once(self):     # preset_spend 5.0(Sonnet이 맞지 않음) → Haiku가 거절 → 1번 부름, ('cause', 'refusal')
  def test_refusal_twice_fails(self):             # refusal(sonnet), refusal(haiku) → 2번 부름, ('cause', 'refusal')
  def test_401_disables(self):                    # FakeError(401) → 1번 부름, 모두 key_rejected, usable False, 다음 classify는 0번 부름
  def test_400_no_retry(self):                    # FakeError(400) → 1번 부름, api_error, usable True
  def test_spend_log_by_model(self):
      # answer_all(SONNET) 두 번(1000/200) → total 0.008, byModel == {'claude-sonnet-5-5': {'calls': 2, 'timeouts': 0,
      # 'inputTokens': 2000, 'outputTokens': 400, 'cacheWriteTokens': 0, 'cacheReadTokens': 0, 'usd': 0.008}},
      # days['2026-11-28']도 같은 수, schema 'lv-stat-spend/1', 파일 0o600
  def test_cache_tokens_booked(self):             # R32: usage의 캐시 칸을 배수로 값 매김
      # answer_all(SONNET, cw=10_000) 다음 answer_all(SONNET, cr=10_000)(둘 다 1000/200) →
      # byModel[SONNET] == {'calls': 2, 'timeouts': 0, 'inputTokens': 2000, 'outputTokens': 400, 'cacheWriteTokens': 10000,
      # 'cacheReadTokens': 10000, 'usd': 0.034}(0.029 + 0.005). usage에 캐시 칸이 없거나 None이면 0으로 셈
  def test_timeout_books_call_bound(self):        # R31
      pb = self.h.prompt_bytes([(0, '줄 가')]); bs, bh = llm.call_bound_usd(llm.SONNET, pb), llm.call_bound_usd(llm.HAIKU, pb)
      # FakeTimeout 다음 answer_all(SONNET)(1000/200) → 2번 부름, sleeps [2], ok, totals: calls 1, timeouts 1, usd == bs + 0.004
      # FakeTimeout 계속 → 4번 부름, 모두 ('cause', 'api_error'), timeouts 4, calls 0, usd == 4 × bs
      # 누계 5 - bs - 1e-9에서 FakeTimeout 다음 answer_all → 부른 모델 [sonnet, haiku](상한을 더한 누계로 다시 고름)
      # 누계 10 - bh - 1e-9에서(Sonnet은 맞지 않음) FakeTimeout → 1번만 부름, ('cause', 'cap_reached'), usable False, 끝 누계 <= 10
  def test_cost_booked_from_response_model(self):
      # Sonnet을 골랐는데 답의 model이 'claude-haiku-5-5'(1000/200) → haiku 칸에 0.0002
      # 답의 model이 'claude-unknown' → 그 이름 칸에 Sonnet 값 0.004
  def test_switches_to_haiku_at_5_usd(self):      # R1
      pb = self.h.prompt_bytes([(0, '줄 가')]); b = llm.call_bound_usd(llm.SONNET, pb)
      for preset, want in ((5.0 - b - 1e-9, llm.SONNET), (5.0 - b + 1e-9, llm.HAIKU)):
          with self.subTest(preset=preset):
              client, h = self.fresh(preset); h.classify([(K1, '줄 가')]); self.assertEqual(client.calls[0]['model'], want)
      # 큰 답(cache_creation_input_tokens = system 바이트, input_tokens = user 바이트, output = MAX_TOKENS, model = 요청 모델)으로
      # 누계 4.5에서 120줄(6묶음): 부를 때마다 Sonnet이면 '부르기 전 누계 + 상한 <= 5', Haiku면 '<= 10',
      # 모델 차례는 Sonnet…Haiku…(되돌아가지 않음), 끝에 byModel[SONNET]['usd'] <= 5.0
  def test_cap_never_exceeded(self):              # Review Focus 4
      pb = self.h.prompt_bytes([(0, '줄 가'), (1, '줄 나')]); b = llm.call_bound_usd(llm.HAIKU, pb)
      preset_spend(self.spend_path, llm.CAP_USD - b - 1e-9)   # Sonnet은 맞지 않음
      # 답의 usage 90000/8000(비용 0.013, 상한보다 큼) → 첫 묶음 1번(Haiku), 다음 묶음은 부르지 않고 ('cause', 'cap_reached'),
      # usable False, 부를 때마다 '부르기 전 누계 + 상한 <= 10', 끝 누계 <= 10 + 0.013
  def test_switch_and_key_checked_before_import(self):   # Review Focus 4, LLM 스위치
      with mock.patch.dict(sys.modules, {'anthropic': None}):
          for env, cause in (({}, 'llm_off'), ({'LV_LLM_ENABLED': 'off', 'ANTHROPIC_API_KEY': 'sk-test-fake'}, 'llm_off'),
                             ({'LV_LLM_ENABLED': 'ON', 'ANTHROPIC_API_KEY': 'sk-test-fake'}, 'llm_off'),
                             ({'LV_LLM_ENABLED': 'on'}, 'no_key'), ({'LV_LLM_ENABLED': 'on', 'ANTHROPIC_API_KEY': '  '}, 'no_key')):
              h = llm.open_llm(self.tmp, self.d, env=env)
              self.assertEqual((h.usable, h.cause), (False, cause)); self.assertEqual(h.classify([(K1, 'x')]), {K1: ('cause', cause)})
              self.assertGreater(h.estimate_usd(1), 0)
  def test_no_sdk(self):                          # env on + 'sk-test-fake' + sys.modules anthropic None → no_sdk
  def test_client_args_and_key_not_logged(self):  # 가짜 anthropic 모듈(Anthropic, APITimeoutError): Anthropic(api_key='sk-test-fake',
                                                  # max_retries=0, timeout=120), http_client를 주면 그것도 넘김,
                                                  # 만든 Llm의 timeout_errors == (가짜 APITimeoutError,), 로그에 키 없음
  def test_open_cap_reached(self):                # 누계 9.999 → cap_reached
  def test_cost_bound_and_estimate(self):         # 값표·캐시 배수는 claude-api 스킬에서 옮긴 값
      self.assertAlmostEqual(llm.cost_usd(llm.HAIKU, 100_000, 1000), 0.0105, places=9)
      self.assertAlmostEqual(llm.cost_usd(llm.HAIKU, 100_001, 1000), 0.0525005, places=9)
      self.assertAlmostEqual(llm.cost_usd(llm.SONNET, 100_001, 1000), 0.210002, places=9)          # Sonnet은 긴 값 없음
      self.assertAlmostEqual(llm.cost_usd('claude-sonnet-5-5-20261101', 1000, 200), 0.004, places=9)  # 날짜 붙은 이름
      self.assertAlmostEqual(llm.cost_usd('claude-unknown', 1000, 200), 0.004, places=9)             # 모르면 비싼 값
      self.assertAlmostEqual(llm.cost_usd(llm.SONNET, 1000, 200, cache_write_tokens=10_000), 0.029, places=9)   # 쓰기 1.25배
      self.assertAlmostEqual(llm.cost_usd(llm.SONNET, 1000, 200, cache_read_tokens=10_000), 0.005, places=9)    # 읽기 0.05배
      self.assertAlmostEqual(llm.cost_usd(llm.HAIKU, 1000, 200, cache_write_tokens=10_000), 0.00145, places=9)
      self.assertAlmostEqual(llm.cost_usd(llm.HAIKU, 1000, 200, cache_read_tokens=10_000), 0.0003, places=9)    # 읽기 0.1배
      self.assertAlmostEqual(llm.cost_usd(llm.HAIKU, 1000, 200, cache_read_tokens=100_000), 0.006, places=9)    # 캐시 토큰도 100K에 듦
      self.assertAlmostEqual(llm.call_bound_usd(llm.SONNET, 30_000), 0.155, places=9)
      self.assertAlmostEqual(llm.call_bound_usd(llm.HAIKU, 30_000), 0.00775, places=9)
      self.assertEqual(llm.pick_model(0.0, 30_000), llm.SONNET); self.assertEqual(llm.pick_model(4.87, 30_000), llm.HAIKU)
      self.assertIsNone(llm.pick_model(9.994, 30_000)); self.assertEqual(llm.pick_model(0.0, 30_000, haiku_only=True), llm.HAIKU)
      self.assertEqual(llm.estimate_usd(0, 20000), 0.0)
      self.assertAlmostEqual(llm.estimate_usd(20, 20000), 0.0578, places=9)                  # 고정 몫은 캐시 쓰기 값
      self.assertAlmostEqual(llm.estimate_usd(21, 20000), 0.08482, places=9)
      self.assertAlmostEqual(llm.estimate_usd(20, 20000, spent=4.99), 0.00289, places=9)   # Sonnet이 $5를 넘어 Haiku
      self.assertEqual(llm.estimate_usd(20, 20000, spent=9.999), 0.0)                        # $10을 넘는 묶음은 넣지 않음
  def test_system_prompt_from_defs(self):
      s = llm.build_system(self.d)
      for line in ('- L 프로그래밍 활용', '- A AI 기술'): self.assertIn(line, s)
      for name in self.d.capabilities: self.assertIn(name, s)
      for n, t in self.d.techs.items():
          if t['categories']: self.assertIn(n, s)
      for b in defs.BRANCHES: self.assertIn(b, s)
      self.assertEqual(s, llm.build_system(self.d)); self.assertLess(len(s.encode('utf-8')), 50_000)
  def test_parse_results_filters(self):           # 모르는 id·칸 빠짐·exclude 'maybe'인 결과는 버림
  ```
- [ ] **Step 2: 돌려서 실패 확인.** `python3 -m unittest discover -s lv-stat/service/tests -p 'test_classify_llm.py' -v` → FAIL(`No module named 'llm'`).
- [ ] **Step 3: 구현.** 위 시그니처·요청 모양·다시 부르기 판단대로 쓴다. 머리 설명에 여섯을 적는다. ① 비용 상한 두 겹(전용 워크스페이스 한도 $10 + 서버 누계 $10, Sonnet은 누계 $5까지). ② `LV_LLM_ENABLED=on`이고 키가 있을 때만 부르고, 아니면 규칙만 쓴다. ③ 공고 글은 요청에만 담기고 저장·로그에는 남지 않는다. ④ 서버 쪽 fallbacks를 쓰지 않는 까닭. ⑤ 지시문 캐시(5분, system 블록 하나)와 캐시 배수의 출처(claude-api 스킬, 2026-11-28). ⑥ 시간 초과는 그 호출의 상한을 누계에 더한다(보수적).
- [ ] **Step 4: 돌려서 통과 확인.** 같은 명령 → `OK`(3.10 포함).
- [ ] **Step 5: 커밋.** `git add lv-stat/service/llm.py lv-stat/service/tests/test_classify_llm.py` 다음 `feat(lv-stat): LLM으로 남은 줄 분류(Sonnet $5 → Haiku, 프롬프트 캐시, 모델별 비용 기록·$10 상한)` + 끝줄.

---


### Task 12 (A11): LLM 꾸러미 lock과 진짜 SDK 시험 (`requirements-llm.lock`, `tests/test_llm_sdk.py`)

A7 다음에 한다(A8보다 앞). D7과 D5의 실제 배포보다 앞이다.

**Files:**
- Create: `lv-stat/service/requirements-llm.in`(한 줄 `anthropic>=1,<2`. lock의 원본)
- Create: `lv-stat/service/requirements-llm.lock`(생성한다. 손으로 고치지 않는다)
- Create: `lv-stat/service/tests/test_llm_sdk.py`(진짜 SDK 시험. SDK가 없으면 건너뛰고, `LV_REQUIRE_LLM=1`이면 실패)
- Create: `lv-stat/service/tests/test_requirements_llm.py`(lock 모양 시험, 표준 라이브러리만. 이름이 `test_llm`으로 시작하지 않아 plain 3.10 실행에 든다)

**Interfaces:**
- Consumes: A7 `open_llm`, `schema`, `build_system`, `cost_usd`, `call_bound_usd`, `SONNET`, `HAIKU`, `MAX_TOKENS`, `RETRIES`.
- Produces:
  - lock: `anthropic` 1.x와 모든 하위 꾸러미(`--no-deps`로 설치하므로 전부)를 `==`와 `--hash=sha256:`로 고정한다. 1.x의 HTTP 라이브러리는 `httpx2`다. CPython 3.10·3.12 × manylinux x86_64(CI 3.10, EC2 3.12)와 macOS arm64(로컬)의 wheel 해시가 든다. 설치는 `--require-hashes --only-binary=:all: --no-deps`다(D5·D7과 같은 플래그).
  - 시험 약속: SDK가 있어야 하는 시험은 `tests/test_llm_*.py`에만 있다. `LV_REQUIRE_LLM=1`이면 SDK가 없을 때 건너뛰지 않고 실패하고, SDK가 있으면 건너뛰는 시험이 0개다(D7은 1개 이상 돌았는지 본다).

- [ ] **Step 1: 실패하는 시험 쓰기.**
  - `test_requirements_llm.py`(표준 라이브러리):
    ```python
    def test_lock_shape(self):
        reqs = logical_lines(LOCK)   # 뒤 '\' 이은 줄, 주석·빈 줄 뺌
        self.assertTrue(reqs)
        for r in reqs:
            self.assertRegex(r, r'^[A-Za-z0-9][A-Za-z0-9._-]*==[0-9][^ ;]*( ; [^\\]+)?( --hash=sha256:[0-9a-f]{64})+$', r)
            for bad in ('-e ', '--index-url', '--extra-index-url', '--find-links', '--trusted-host', '://', 'git+'):
                self.assertNotIn(bad, r)
        names = [pep503(r.split('==')[0]) for r in reqs]
        self.assertEqual(len(names), len(set(names)))
        self.assertIn('httpx2', names); self.assertTrue(any(r.startswith('anthropic==1.') for r in reqs))
    def test_in_file(self):   # 주석이 아닌 줄은 'anthropic>=1,<2' 하나
    ```
  - `test_llm_sdk.py`:
    ```python
    HAVE_SDK = importlib.util.find_spec('anthropic') is not None
    REQUIRE = os.environ.get('LV_REQUIRE_LLM') == '1'

    class SdkPresentTest(unittest.TestCase):
        def test_sdk_importable_when_required(self):
            if not HAVE_SDK and not REQUIRE: self.skipTest('anthropic 없음(작업자 venv에만 있음)')
            self.assertTrue(HAVE_SDK, 'LV_REQUIRE_LLM=1인데 anthropic을 불러올 수 없음')
            import anthropic, httpx2  # noqa: F401
            self.assertEqual(anthropic.__version__.split('.')[0], '1')

    @unittest.skipUnless(HAVE_SDK, 'anthropic 없음(작업자 venv에만 있음)')
    class RealSdkTest(unittest.TestCase):
        # 진짜 SDK에 httpx2.MockTransport(handler)를 끼운다. handler는 받은 httpx2.Request를 self.seen에 적고
        # replies를 차례로 돌려준다(예외면 낸다). 네트워크는 쓰지 않는다.
        # 답 모양 ok(model, usage=None): {'id': 'msg_test', 'type': 'message', 'role': 'assistant', 'model': <모델>,
        #   'content': [{'type': 'text', 'text': json.dumps({'results': [...]})}], 'stop_reason': 'end_turn', 'stop_sequence': None,
        #   'usage': usage 또는 {'input_tokens': 1000, 'output_tokens': 200}}. 거절은 stop_reason 'refusal', content [].
        #   오류는 httpx2.Response(<상태>, json={'type': 'error', 'error': {'type': …, 'message': '합성'}}).
        def open(self, replies):
            # llm.open_llm(tmp, 진짜 defs, env={'LV_LLM_ENABLED': 'on', 'ANTHROPIC_API_KEY': 'sk-test-fake'},
            #   http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)), sleep=self.sleeps.append)
        def test_request_on_the_wire(self):
            h = self.open([ok(model=llm.SONNET)]); out = h.classify([(K1, '합성 줄 하나')])
            (req,) = self.seen; body = json.loads(req.content)
            self.assertEqual((req.method, req.url.path, req.headers['x-api-key']), ('POST', '/v1/messages', 'sk-test-fake'))
            self.assertEqual((body['model'], body['max_tokens']), (llm.SONNET, llm.MAX_TOKENS))
            self.assertEqual(body['system'], [{'type': 'text', 'text': llm.build_system(self.d), 'cache_control': {'type': 'ephemeral'}}])
            self.assertEqual(body['output_config'], {'effort': 'low', 'format': {'type': 'json_schema', 'schema': llm.schema(self.d)}})
            self.assertFalse({'temperature', 'top_p', 'top_k', 'thinking', 'tool_choice', 'tools', 'fallbacks', 'cache_control'} & set(body))
            self.assertNotIn('anthropic-beta', req.headers)
            self.assertEqual(out[K1][0], 'ok'); self.assertEqual(h.totals()['byModel'][llm.SONNET]['calls'], 1)
        def test_cache_usage_and_timeout_on_the_wire(self):   # R31·R32
            h = self.open([ok(model=llm.SONNET, usage={'input_tokens': 1000, 'output_tokens': 200,
                                                         'cache_creation_input_tokens': 10_000, 'cache_read_input_tokens': 0})])
            h.classify([(K1, '합성 줄 하나')]); t = h.totals()['byModel'][llm.SONNET]
            self.assertEqual((t['cacheWriteTokens'], t['cacheReadTokens']), (10_000, 0))
            self.assertAlmostEqual(t['usd'], llm.cost_usd(llm.SONNET, 1000, 200, cache_write_tokens=10_000), places=9)
            # 새 h: handler가 첫 요청에 httpx2.ReadTimeout('합성', request=req)를 냄 → SDK가 anthropic.APITimeoutError로 바꿈 →
            # 요청 2번, sleeps [2], timeouts 1, usd == call_bound_usd(SONNET, h.prompt_bytes([(0, '합성 줄 하나')])) + 0.004
        def test_sdk_does_not_retry_on_its_own(self):   # 529 계속 → 요청 1 + RETRIES번(SDK max_retries 0), api_error, sleeps [2, 4, 8]
        def test_status_and_connection_errors(self):    # 401 → 1번 key_rejected / 400 → 1번 api_error /
                                                        # handler가 httpx2.ConnectError → 1 + RETRIES번 api_error, timeouts 0
        def test_refusal_then_haiku_on_the_wire(self):  # 첫 답 refusal(model sonnet) → 둘째 요청 body model == haiku → ok
        def test_messages_create_has_output_config(self):   # inspect.signature(anthropic.Anthropic(api_key='sk-test-fake').messages.create)
    ```
- [ ] **Step 2: 돌려서 실패 확인.**
  - `python3 -m unittest discover -s lv-stat/service/tests -p 'test_requirements_llm.py' -v` → FAIL(lock이 없음).
  - `LV_REQUIRE_LLM=1 python3 -m unittest discover -s lv-stat/service/tests -p 'test_llm_*.py' -v` → FAIL(시스템 python3에 `anthropic`이 없음. 있으면 그 사실을 적고 lock 시험의 FAIL만 본다).
- [ ] **Step 3: 구현.** `.in`을 쓰고 lock을 만든다(PyPI가 필요하다. `uv`가 없거나 풀리지 않으면 멈추고 BLOCKED로 알린다. 해시를 손으로 적지 않는다).
  ```
  uv pip compile lv-stat/service/requirements-llm.in --universal --python-version 3.10 \
    --generate-hashes --only-binary :all: -o lv-stat/service/requirements-llm.lock
  ```
  `--universal`은 3.10 이상의 모든 플랫폼에 맞게 푼다(3.11 전에만 필요한 꾸러미에는 marker가 붙는다). 판의 모든 wheel 해시가 들어간다.
- [ ] **Step 4: 돌려서 통과 확인.** `$SCRATCH`는 이 세션의 scratchpad다.
  - `python3 -m unittest discover -s lv-stat/service/tests -p 'test_requirements_llm.py' -v` → OK(3.10 포함).
  - macOS arm64, 3.12와 3.10(`python3`, `$(uv python find 3.10)`) 각각:
    ```
    "$PY" -m venv "$SCRATCH/llm-$V" && "$SCRATCH/llm-$V/bin/python" -I -m pip --isolated install --no-input \
      --disable-pip-version-check --require-hashes --only-binary=:all: --no-deps -r lv-stat/service/requirements-llm.lock
    "$SCRATCH/llm-$V/bin/python" -I -c 'import anthropic, httpx2'
    LV_REQUIRE_LLM=1 "$SCRATCH/llm-$V/bin/python" -m unittest discover -s lv-stat/service/tests -p 'test_llm_*.py' -v   # OK, skipped 0
    "$SCRATCH/llm-$V/bin/python" -m unittest discover -s lv-stat/service/tests -v                                      # 전체 OK
    ```
  - manylinux x86_64, cp310과 cp312(받기만, 설치하지 않음): 모든 줄이 해시가 맞는 wheel로 받아져야 한다.
    ```
    python3 -m pip download --no-input --disable-pip-version-check --require-hashes --only-binary=:all: --no-deps \
      --implementation cp --python-version 3.10 --platform manylinux_2_17_x86_64 --platform manylinux2014_x86_64 \
      --platform manylinux_2_28_x86_64 -r lv-stat/service/requirements-llm.lock -d "$SCRATCH/llm-dl-310"
    ```
    (3.12도 같은 명령에 `--python-version 3.12`, `-d "$SCRATCH/llm-dl-312"`)
  - plain `python3 -m unittest discover -s lv-stat/service/tests -v`에서는 `test_llm_sdk.py`가 skipped로 나오고 OK다.
- [ ] **Step 5: 커밋.** `git add lv-stat/service/requirements-llm.in lv-stat/service/requirements-llm.lock lv-stat/service/tests/test_llm_sdk.py lv-stat/service/tests/test_requirements_llm.py` 다음 `feat(lv-stat): LLM 꾸러미 lock(anthropic 1.x, 해시 고정)과 진짜 SDK 시험` + 끝줄.

---


### Task 13 (A8): 스테이징 백엔드 공고 읽기 (`backend_api.py`)

**Files:**
- Create: `lv-stat/service/backend_api.py`(표준 라이브러리 `urllib`만, 1판 `ghapi.py`와 같은 방식)
- Test: `lv-stat/service/tests/test_backend_api.py`. 127.0.0.1 빈 포트에 가짜 서버(`ThreadingHTTPServer`)를 띄운다(`test_ghapi.FakeGitHub`와 같은 꼴에 경로별 늦게 답하기 `delay[path]`를 더함). Review Focus 3의 백엔드 쪽 시험이 여기 있다.

**Interfaces:**
- Consumes: A2 `lines.line_key`. 백엔드 `PostingController`: 목록 `PageResponse{content[{postingId,…}], page, size, totalElements, totalPages}`, 상세 `PostingDetailResponse{postingId, …, analysis{recruitUnits[{items[{itemId, category, seq, text, quote, requirements[…]}]}]} | null}`.
- Produces:
  - 상수: `DEFAULT_BASE = 'http://127.0.0.1:18081'`, `PAGE_SIZE = 100`(백엔드 최대), `MAX_PAGES = 50`, `TIMEOUT_S = 15`, `RETRIES = 2`(「Claude 임시값」 셋), `STATUS_OPEN = '진행'`, `_sleep = time.sleep`(시험이 바꿈)
  - `class BackendError(Exception)`, `class Gone(BackendError)`(404)
  - `base_url(env=None) -> str`: `LV_BACKEND_URL` 또는 기본값이다. http·https만 받는다. 사용자·암호·쿼리·조각이 있으면 BackendError다. 끝 `/`는 지운다.
  - `get_json(path, timeout=None) -> object`: timeout이 None이면 부를 때의 `TIMEOUT_S`를 쓴다(시험이 바꿈). GET이고 헤더는 `Accept: application/json`, `User-Agent: lv-stat-worker`다. 404는 Gone이다. 5xx·연결 오류·시간 초과는 `RETRIES`번 다시 하고 기다림은 1초, 2초다. 다른 4xx와 깨진 JSON은 바로 BackendError다. 메시지에는 상태 코드만 넣는다.
  - `list_postings() -> tuple[list[int], bool]`: `GET /api/postings?status=%EC%A7%84%ED%96%89&page={p}&size=100`을 `p = 0…`으로 부른다.
    - 내용이 비거나 `p + 1 >= totalPages`이면 멈춘다.
    - `postingId`가 양의 정수인 것만 처음 나온 차례로 겹치지 않게 모은다.
    - 둘째 쪽부터 실패하면 (받은 만큼, False)다. 첫 쪽이 실패하면 BackendError다. `MAX_PAGES`에 닿고 쪽이 더 있으면 complete는 False다.
  - `posting_detail(posting_id) -> dict`: `GET /api/postings/{id}`. 답의 `postingId`가 다르면 BackendError다.
  - `posting_lines(detail) -> list[tuple[str, str, list]]`: (lineKey, 줄 글, requirements)다.
    - 모집 단위와 항목은 받은 차례로 돈다. `category`가 `필수`·`우대`인 것만 본다.
    - `line_key`가 None이면 뺀다. 같은 키는 처음 것 하나만 남긴다(그 요건을 쓴다).
    - `analysis`가 null이면 []다.

- [ ] **Step 1: 실패하는 시험 쓰기.**
  ```python
  LIST = '/api/postings?status=%EC%A7%84%ED%96%89&page={}&size=100'
  def test_list_reads_all_pages(self):
      self.fake.routes[LIST.format(0)] = page([3, 2], total_pages=2); self.fake.routes[LIST.format(1)] = page([1], total_pages=2)
      self.assertEqual(backend_api.list_postings(), ([3, 2, 1], True))
      self.assertEqual([p for p, _ in self.fake.seen], [LIST.format(0), LIST.format(1)])
  def test_list_dedupes_and_skips_bad_ids(self):   # [3, 3, 0, '4', None] → [3]
  def test_list_partial_when_later_page_fails(self):   # 2쪽 503 세 번 → ([3, 2], False)
  def test_list_raises_when_first_page_fails(self):    # 1쪽 500 → BackendError
  def test_list_stops_at_max_pages(self):              # MAX_PAGES 2로 바꿈, totalPages 5 → 요청 2번, complete False
  def test_detail_ok_and_id_checked(self):             # postingId가 다르면 BackendError
  def test_detail_404_is_gone(self):
  def test_5xx_retried_then_ok(self):                   # 503, 502, 200 → 성공, sleeps [1, 2]
  def test_5xx_gives_up(self):                          # 500 계속 → 요청 3번, BackendError
  def test_slow_backend_times_out_then_gives_up(self):  # Review Focus 3 '느린 백엔드'
      self.fake.routes['/api/postings/7'] = [resp(200, {'postingId': 7, 'analysis': None})]; self.fake.delay['/api/postings/7'] = 1.0
      with mock.patch.object(backend_api, 'TIMEOUT_S', 0.2), self.assertRaises(backend_api.BackendError):
          backend_api.posting_detail(7)
      self.assertEqual([p for p, _ in self.fake.seen], ['/api/postings/7'] * 3); self.assertEqual(self.sleeps, [1, 2])
  def test_4xx_and_bad_json_fail_fast(self):            # 400 → BackendError 요청 1번, 200 + 'not json' → BackendError
  def test_base_url(self):                              # 없음 → DEFAULT_BASE, 'http://127.0.0.1:9/' → 'http://127.0.0.1:9',
                                                        # 'ftp://x'·'http://u:p@h'·'http://h/?q=1' → BackendError
  def test_posting_lines(self):
      detail = {'postingId': 7, 'analysis': {'recruitUnits': [
          {'items': [item('업무', '합성 업무 줄'), item('필수', 'Java 기반 백엔드 개발 경험', [r1]), item('우대', '  ')]},
          {'items': [item('우대', 'Java  기반 백엔드 개발 경험', [r2]), item('기타', '합성 기타 줄'), item('우대', '자바 개발 경험')]}]}}
      self.assertEqual(backend_api.posting_lines(detail),
                       [(K1, 'Java 기반 백엔드 개발 경험', [r1]), (K2, '자바 개발 경험', [])])
      self.assertEqual(backend_api.posting_lines({'postingId': 7, 'analysis': None}), [])
  ```
- [ ] **Step 2: 돌려서 실패 확인.** `python3 -m unittest discover -s lv-stat/service/tests -p 'test_backend_api.py' -v` → FAIL(`No module named 'backend_api'`).
- [ ] **Step 3: 구현.** 위 시그니처대로 쓴다.
- [ ] **Step 4: 돌려서 통과 확인.** 같은 명령 → `OK`(3.10 포함).
- [ ] **Step 5: 커밋.** `git add lv-stat/service/backend_api.py lv-stat/service/tests/test_backend_api.py` 다음 `feat(lv-stat): 스테이징 백엔드 공고 읽기` + 끝줄.

---


### Task 14 (A9): 공고 줄 매핑 실행 (`mapping.py`)

**Files:**
- Create: `lv-stat/service/mapping.py`
- Modify: `lv-stat/service/CONTRACT.md`. 파일 끝에 새 절 `## 공고 줄 기록 (lines/)`를 더한다(위치는 절 제목으로만 찾는다).
  - 폴더와 권한
  - lineKey의 정확한 정의와 시험 값 표(A2의 `VECTORS` 전부. 특수 글자는 이스케이프로 적는다. C9도 이 표로 시험한다)
  - 줄 기록·`postings.json`·`report.json`·`llm-spend.json`의 칸(아래 CONTRACT ADDITIONS C2와 같은 글)
  - status·reason·cause·attempts의 뜻과 일관성 규칙, failed 줄을 다시 보내는 규칙(작업자 시작마다, 줄마다 3번까지)
  - 공고 글을 담을 칸이 없다는 점, `.mapping.lock`이 `.worker.lock`과 따로라는 점
- Test: `lv-stat/service/tests/test_mapping.py`. 메모리 안의 가짜 api와 가짜 LLM을 쓴다. Review Focus 3·4의 시험이 여기 있다.

**Interfaces:**
- Consumes: A1 `load`. A2 `LineStore`, `make_record`, `now_iso`, `UNAVAILABLE`, `FAILED`, `CAUSES`. A6 `Rules`, `from_llm`, `map_version`. A7 `open_llm`, `BATCH`. A8 `list_postings`, `posting_detail`, `posting_lines`, `BackendError`, `Gone`.
- Produces:
  - 상수(「Claude 임시값」): `DETAIL_GAP_S = 1.0`(상세 사이 간격. 상세 한 번이 RDS 질의 약 9번), `INDEX_FLUSH = 25`, `RUN_LIMIT_S = 3600`, `STOP_AFTER_FAILS = 5`. 그리고 `TOP_NAMES = 20`, `MAX_ATTEMPTS = 3`(설계 5.2 '줄마다 최대 3번'. 줄마다 LLM에 보내는 실행 수의 상한이고, 한 실행 안의 다시 부르기 A7 `RETRIES`와 다르다). `BATCH`는 `from llm import BATCH`로 이 모듈 이름에 두고 부를 때 읽는다(시험이 `mapping.BATCH`를 바꿈).
  - `class Busy(RuntimeError)`
  - `needs_work(rec, map_version, llm_usable, retry_failed) -> bool`
    - rec가 None이거나 mapVersion이 다르면 참이다.
    - cause가 UNAVAILABLE이면 `llm_usable`이다(`llm_off`·`no_key` 등은 LLM을 쓸 수 있게 되면 다시 보낸다).
    - cause가 FAILED이면 `llm_usable and (retry_failed or rec['attempts'] < MAX_ATTEMPTS)`이다.
    - 그 밖에는 거짓이다.
  - `run(data_dir, *, retry_failed=False, defs=None, api=None, llm=None, clock=time.monotonic, sleep=time.sleep) -> dict`: 돌려주는 값은 report다. `api`의 기본은 `backend_api` 모듈, `llm`의 기본은 `open_llm(data_dir, defs)`다. 작업자 시작 매핑과 `--map-postings`는 `retry_failed=False`라 시도가 3번 미만인 failed 줄을 다시 보낸다. `--retry-failed`(True)는 3번을 다 쓴 failed 줄도 보낸다.
  - `build_report(store, index, *, map_version, listed, list_complete, failed, pending, unknown, llm, started_at, finished_at, complete) -> dict`
- **차례**(호출 수·센 값은 시험이 정한다. 아래는 시험이 정하지 못하는 판단만):
  1. `.mapping.lock`을 `flock(LOCK_EX | LOCK_NB)`로 잡는다. 못 잡으면 `Busy`다. 작업자 잠금(`.worker.lock`)과는 다르다(작업자가 도는 동안 그 자식이 매핑을 돌린다).
  2. 목록을 받는다. 첫 쪽이 실패하면 색인을 그대로 두고 `listComplete` 거짓 보고서를 쓰고 끝낸다.
  3. 받을 공고 = 목록에 있고, 색인에 없거나 색인의 키 중 `needs_work`가 참인 것이 있는 공고(목록 차례).
  4. 공고마다: 둘째부터 `DETAIL_GAP_S` 쉬고 상세를 받는다. 404(`Gone`)면 색인에서 뺀다(닫힌 공고). `BackendError`면 실패로 세고 다음 공고로 간다. 연속 실패가 `STOP_AFTER_FAILS`에 닿거나 `RUN_LIMIT_S`를 넘으면 멈추고, 남은 공고는 `postingsPending`이다.
  5. 줄: 기록이 있고 `needs_work`가 거짓인 줄은 그대로 둔다(다시 분류하지 않고 LLM에 보내지 않는다. 공고를 다른 줄 때문에 다시 받았어도 같다). 같은 lineKey는 이번 실행에서 한 번만 분류한다. 규칙으로 정한 줄은 곧바로 쓴다. ask 줄은 LLM을 쓸 수 있으면 묶음에 넣고(`BATCH`마다 보냄), 아니면 대체 답(또는 undecided)을 `llm.cause`와 함께 쓴다. LLM의 `('ok', 결과)`는 `from_llm(결과, defs, d.fields)`로 쓰고 cause는 null이다. `('cause', c)`는 `d.fields`를 c와 함께 쓴다. c가 FAILED이고 줄이 undecided면 status는 `failed`다.
     - `attempts`(R28): 같은 mapVersion의 옛 기록이 있으면 그 값에서, 없으면 0에서 센다. 이번 실행에서 LLM 답을 받았거나(`ok`) FAILED 원인으로 끝난 줄만 1을 더한다. 규칙만으로 정한 줄, UNAVAILABLE 원인(`cap_reached`·`key_rejected` 포함)으로 남은 줄, 끊겨 기록하지 않은 줄은 늘지 않는다.
  6. 공고는 그 공고의 모든 키에 기록이 생긴 뒤에만 색인에 들어간다(`{'jobId': 'be:' + pid, 'lineKeys': 정렬한 키, 'mappedAt': now}`). 그래서 색인은 없는 기록을 가리키지 않는다. 줄이 없는 공고도 `[]`로 들어간다. `INDEX_FLUSH` 공고마다 색인을 쓴다.
  7. 끝(정상·예외·SIGTERM의 SystemExit 모두 finally): 끝까지 돌았으면 남은 묶음을 보내고, 끊겼으면 묶음에 남은 줄은 기록하지 않는다(다음 실행이 다시 한다). 목록이 완전하고 남은 공고가 0이고 끊기지 않았을 때만 목록에 없는 공고를 색인에서 지운다. 색인·보고서를 쓰고 잠금을 푼다. SystemExit는 그대로 내보낸다.
  - `run.complete` = `listComplete` 그리고 `postingsPending == 0` 그리고 `postingsFailed == 0` 그리고 끊기지 않음. `run.finishedAt`은 끊겨도 쓴다(D8은 배포 시각보다 늦은 `finishedAt`과 `complete`로 끝을 본다).
- **보고서**(C2 + 더한 칸). 색인의 서로 다른 키마다 기록을 읽어 센다.
  - `byStatus`: mapped, excluded_qsh, excluded_none, undecided, failed
  - `bySource`(team·rule·llm)·`byCategory`: mapped 줄만 센다.
  - `topNames`: mapped 줄에서 이름이 나온 줄 수를 세어 [[이름, 수]]로 쓴다. 수가 큰 차례, 같으면 이름 차례로 20개다.
  - `byCause`: CAUSES 8가지마다 센다.
  - `llm`: `llm.totals()`(calls·timeouts·inputTokens·outputTokens·cacheWriteTokens·cacheReadTokens·usd·byModel·capUsd·capReached)에 `pendingLines`와 `estimateUsd = llm.estimate_usd(pendingLines)`(A7의 두 모델 규칙)를 더한다. `pendingLines`는 다음 실행이 LLM을 쓸 수 있을 때 보낼 줄 수다: cause가 UNAVAILABLE인 줄 + cause가 FAILED이고 attempts < `MAX_ATTEMPTS`인 줄.
  - 그 밖: `listed`, `listComplete`, `postings`(색인 공고 수), `postingsFailed`, `postingsPending`, `lines`, `unknownTeamNames`(이번 실행), `mapVersion`, `run{startedAt, finishedAt, complete}`
- 로그(수만): `줄 매핑 시작: 목록 N, 받을 공고 M, LLM yes|no(원인)`, `공고 상세 실패 <번호>: <예외 종류>`, `줄 매핑 끝: 공고 a/목록 b, 줄 c, 매핑 d, 뺌 e, 못 정함 f, 실패 g(시도를 다 쓴 줄 j), 공고 실패 h, 남은 공고 i`.

- [ ] **Step 1: 실패하는 시험 쓰기.**
  - `FakeApi(postings)`: `posting_detail` 부른 번호를 `calls`에 남긴다. `fail`(번호 모음)이면 BackendError를 내고, 없는 번호면 Gone을 낸다. `list_error`면 list가 BackendError를 낸다. `on_detail`이 있으면 상세를 줄 때마다 부른다.
  - `FakeLlm(usable, cause, answers)`: 줄 글 → 결과 또는 원인이다. classify에 간 (키, 글)을 `calls`에 남기고, `totals()`(`{calls: 0, timeouts: 0, inputTokens: 0, outputTokens: 0, cacheWriteTokens: 0, cacheReadTokens: 0, usd: 0.0, byModel: {}, capUsd: 10, capReached: False}`), `estimate_usd(n) = 0.001 * n`을 갖는다. `after_first`면 첫 묶음 뒤 usable을 거짓으로, cause를 `cap_reached`로 바꾼다.
  - `FakeClock`: `advance(s)`로 앞으로 간다.
  - `detail(pid, [(구분, 글, 요건)])`: 백엔드 상세 모양이다.
  - `record(text)`: 그 줄의 기록(`lines/<line_key(text)>.json`). `preset(text, fields, cause, attempts)`: `LineStore.write(make_record(…))`로 기록을 미리 쓴다(색인도 `write_index`로).
  - 줄은 모두 지어낸 것이다.
    - L1 `'Java 기반 백엔드 개발 경험'`(요건 프로그래밍 언어·모두·Java + 백엔드 개발·능력만) → mapped
    - L2 `'관련 분야 경력 3년 이상'` → excluded/none
    - L3 `'TDD 기반 테스트 코드 작성 경험'` → excluded/qsh
    - L4 `'가나다라 마바사 아자차'` → ask
    - L5 `'하나둘셋 넷다섯 여섯'` → ask
  ```python
  REPORT_KEYS = {'schema', 'updatedAt', 'mapVersion', 'listed', 'listComplete', 'postings', 'postingsFailed', 'postingsPending',
                 'lines', 'byStatus', 'bySource', 'byCategory', 'topNames', 'byCause', 'unknownTeamNames', 'llm', 'run'}
  LLM_KEYS = {'calls', 'timeouts', 'inputTokens', 'outputTokens', 'cacheWriteTokens', 'cacheReadTokens', 'usd', 'capUsd',
              'capReached', 'byModel', 'pendingLines', 'estimateUsd'}
  def test_first_run_writes_records_index_report_without_text(self):
      api = FakeApi({11: detail(11, [('필수', L1, R1), ('우대', L2, [])]), 12: detail(12, [('필수', L1, R1), ('우대', L3, [])])})
      rep = mapping.run(self.root, api=api, llm=FakeLlm(False, 'llm_off'), sleep=self.sleeps.append)
      self.assertEqual((rep['listed'], rep['postings'], rep['lines'], rep['postingsFailed']), (2, 2, 3, 0))
      self.assertEqual(rep['byStatus'], {'mapped': 1, 'excluded_qsh': 1, 'excluded_none': 1, 'undecided': 0, 'failed': 0})
      self.assertEqual(rep['bySource'], {'team': 1, 'rule': 0, 'llm': 0})
      self.assertEqual(rep['byCategory'], {'L': 1, 'O': 0, 'B': 1, 'E': 0, 'D': 0, 'F': 0, 'A': 0})
      self.assertEqual(rep['topNames'], [['Java', 1]]); self.assertTrue(rep['run']['complete'])
      self.assertEqual(index_of(self.root)['11']['lineKeys'], sorted([line_key(L1), line_key(L2)]))
      for path in all_files(self.root): self.assertNotIn(L1, open(path, encoding='utf-8').read())   # 줄 글이 어디에도 없음
  def test_report_shape_for_web(self):   # C2·C8·C10이 읽는 칸 전부
      rep = run_once(...)
      self.assertEqual(set(rep), REPORT_KEYS); self.assertEqual(set(rep['llm']), LLM_KEYS)
      self.assertEqual(set(rep['byCause']), set(lines.CAUSES)); self.assertEqual(set(rep['run']), {'startedAt', 'finishedAt', 'complete'})
      self.assertEqual(read_json(<lines/report.json>), rep)
  def test_second_run_fetches_nothing(self):          # 같은 api로 다시 → posting_detail 0번, 보고서 수 같음
  def test_new_posting_only(self):                     # 13 더함 → 13만 받음
  def test_detail_failure_is_counted_and_others_continue(self):   # Review Focus 3
      api.fail = {12}  # 11·12·13 중 12 실패 → 11·13은 색인에 있고 12는 없음, rep['postingsFailed'] == 1, rep['run']['complete'] False
  def test_backend_down_stops_after_five_failures(self):          # Review Focus 3: 8개 모두 실패 → 상세 5번만, postingsFailed 5, postingsPending 3
  def test_time_limit_leaves_rest_pending(self):                  # Review Focus 3: 첫 상세 뒤 clock이 RUN_LIMIT_S + 1 앞으로 감
      # 공고 11·12·13 → 상세 1번, rep['postingsPending'] == 2, rep['run']['complete'] False, 색인에 11
  def test_list_failure_keeps_index(self):             # 첫 실행 뒤 list_error → 색인 그대로, rep['listComplete'] False
  def test_llm_off_leaves_undecided_then_llm_maps_them(self):     # Review Focus 4, LLM 스위치
      rep = run(FakeLlm(False, 'llm_off'))             # L4 → undecided, cause llm_off, attempts 0
      self.assertEqual((rep['byStatus']['undecided'], rep['byCause']['llm_off'], rep['llm']['pendingLines']), (1, 1, 1))
      self.assertAlmostEqual(rep['llm']['estimateUsd'], 0.001)
      rep = run(FakeLlm(False, 'no_key'))              # 여전히 쓸 수 없음 → 상세 0번, 기록 그대로(attempts 0)
      rep = run(FakeLlm(True, None, {L4: ('ok', MAPPED_A)}))   # 그 공고만 다시 받아 L4 mapped, source llm, cause None, attempts 1
  def test_cap_reached_mid_run_leaves_rest_undecided(self):       # Review Focus 4: mapping.BATCH를 1로 바꾸고 ask 줄 3개
      # FakeLlm(after_first=True) → 첫 줄만 llm(attempts 1), 나머지 2줄 undecided + cap_reached(attempts 0), classify 1번
  def test_fallback_line_kept_when_llm_unusable(self):   # '프론트엔드 화면과 API 연동 경험' + API 설계 → mapped ['F'], cause llm_off
  def test_failed_lines_retried_up_to_three_attempts(self):   # R28: 작업자 시작마다 다시, 줄마다 3번까지
      api = FakeApi({11: detail(11, [('필수', L4, [])])}); bad = lambda: FakeLlm(True, None, {L4: ('cause', 'bad_output')})
      for n in (1, 2, 3):
          rep = mapping.run(self.root, api=api, llm=bad(), sleep=self.sleeps.append)
          self.assertEqual((record(L4)['status'], record(L4)['cause'], record(L4)['attempts']), ('failed', 'bad_output', n))
      self.assertEqual((rep['byStatus']['failed'], rep['llm']['pendingLines']), (1, 0))   # 3번을 다 쓴 줄은 남은 줄이 아님
      api.calls.clear(); llm4 = bad(); mapping.run(self.root, api=api, llm=llm4, sleep=self.sleeps.append)
      self.assertEqual((api.calls, llm4.calls), ([], []))                                  # 4번째 시작: 받지도 보내지도 않음
      mapping.run(self.root, retry_failed=True, api=api, llm=bad(), sleep=self.sleeps.append)
      self.assertEqual(record(L4)['attempts'], 4)                                          # --retry-failed는 다 쓴 줄도 보냄
  def test_refetched_posting_sends_only_lines_needing_work(self):   # R28
      # preset: L4 failed(bad_output, attempts 3), L5 undecided(llm_off, attempts 0), 색인 11 → [L4, L5], 상세 11은 [L4, L5]
      # FakeLlm(True, None, {L5: ('ok', MAPPED_A)}) → 공고 11을 받음, classify에 간 줄은 L5뿐, L5 attempts 1,
      # L4 기록은 그대로(failed, attempts 3)
  def test_needs_work_table(self):                         # (rec, llm_usable, retry_failed) → 값
      # None → 참 / mapVersion 다름 → 참(LLM과 무관) / cause None → 거짓 / llm_off·쓸 수 없음 → 거짓 / llm_off·쓸 수 있음 → 참 /
      # bad_output·attempts 2 → 참 / bad_output·attempts 3 → 거짓 / attempts 3 + retry_failed → 참 /
      # api_error·쓸 수 없음 + retry_failed → 거짓
  def test_map_version_change_reclassifies(self):          # classify.RULES_VERSION을 바꾸면 모든 공고를 다시 받고 mapVersion이 새 값,
                                                           # 옛 기록이 attempts 3이었어도 새 판에서는 0부터 셈(이번에 보냈으면 1)
  def test_gone_and_pruned(self):                          # 12가 목록에서 빠짐 → 색인에서 지움, 13 상세 404 → 색인에 없음
  def test_busy_when_locked(self):                         # .mapping.lock을 잡아 둠 → Busy
  def test_throttle_between_details(self):                 # 공고 3개 → sleeps == [1.0, 1.0]
  def test_shared_line_classified_once(self):              # 두 공고에 같은 줄 → Rules.decide가 그 줄을 1번만 받음
  def test_sigterm_flushes_index_and_report(self):         # 둘째 상세에서 SystemExit(143) → SystemExit가 그대로 나감,
                                                           # 색인에 첫 공고, rep['run']['complete'] False, finishedAt 있음, 잠금 풀림
  ```
- [ ] **Step 2: 돌려서 실패 확인.** `python3 -m unittest discover -s lv-stat/service/tests -p 'test_mapping.py' -v` → FAIL(`No module named 'mapping'`).
- [ ] **Step 3: 구현.** 위 차례대로 쓰고 CONTRACT.md에 절을 더한다.
- [ ] **Step 4: 돌려서 통과 확인.** 같은 명령 → `OK`(3.10 포함). 그다음 `python3 -m unittest discover -s lv-stat/service/tests -v` 전체 → `OK`. 공통 규칙의 날 글자 검사를 `lv-stat/service/CONTRACT.md lv-stat/service/mapping.py lv-stat/service/tests/test_mapping.py`에 돌린다 → `[]`(CONTRACT.md의 lineKey 표도 이스케이프로만 적었는지 본다).
- [ ] **Step 5: 커밋.** `git add lv-stat/service/mapping.py lv-stat/service/tests/test_mapping.py lv-stat/service/CONTRACT.md` 다음 `feat(lv-stat): 공고 줄 매핑 실행(줄 기록·공고 색인·점검 숫자·줄마다 3번까지 다시)` + 끝줄.

---


### Task 15 (A10): 작업자에 매핑 잇기 (`worker.py`)

B12보다 먼저 한다. B12는 아래 고리 조각(`_mapper_start`·`_mapper_reap`·`_mapper_stop`)을 그대로 두고 그 위에 다시 맞춘다.

**Files:**
- Modify: `lv-stat/service/worker.py`
  - 모듈 머리 설명(docstring): 매핑 실행 두 가지를 적는다(작업자 시작 때의 자식 프로세스, 서버에서 손으로 돌리는 `--map-postings`).
  - 상수 묶음(`LOCK`·`SECRET_ENV` 옆): `GITHUB_SECRETS = ('LV_GITHUB_TOKEN', 'GH_TOKEN', 'GITHUB_TOKEN', 'GH_ENTERPRISE_TOKEN', 'GITHUB_ENTERPRISE_TOKEN')`
  - `self_check`: Linguist 점검 다음에 정의 파일 점검을 더한다.
  - `main`: 인자 `--map-postings`·`--retry-failed`.
  - `_run`: 매핑을 띄우고, 거두고, 끝낸다.
  - 새 함수: `start_mapping`, `_mapper_start`, `_mapper_reap`, `_mapper_stop`, `_map`
- Modify: `lv-stat/service/tests/test_worker.py`. `MainTest.main()`이 `worker.start_mapping`을 기록만 하는 가짜로 바꾼다. 기존 시험이 진짜 자식 프로세스를 띄우지 않게 하려는 것이다.
- Modify: `lv-stat/service/CONTRACT.md` `## 작업자 실행` 절: 시작 매핑과 줄마다 다시 보내기, 서버 손 실행, 환경 변수, 「Claude 임시값」을 적고, 대기열을 막지 않는다는 점을 적는다.
- Test: `lv-stat/service/tests/test_worker.py`에 새 class `MappingTest`를 둔다. Review Focus 3의 '대기열을 막지 않음' 시험이 여기 있다.

**Interfaces:**
- Consumes: A9 `mapping.run`, `mapping.Busy`(`_map` 안에서 늦게 불러온다). A1 `defs.load`(자체 점검).
- Produces:
  - CLI `python3 -I -u worker.py --data-dir <dir> --map-postings [--retry-failed]`
    - `--map-postings`는 이 프로세스에서 매핑 한 번을 돌리고 끝낸다(`retry_failed=False`: 시작 매핑과 같은 규칙). `.worker.lock`은 잡지 않는다. 끝까지 돌면 0, 다른 매핑이 돌고 있으면 1이다.
    - `--retry-failed`를 더하면 시도 3번(`mapping.MAX_ATTEMPTS`)을 다 쓴 `failed` 줄도 다시 보낸다(서버에 접속한 사람이 손으로 쓸 때).
    - `--retry-failed`를 `--map-postings` 없이 쓰거나, `--map-postings`를 `--once`·`--self-check`와 같이 쓰면 argparse 오류다.
  - `start_mapping(root, spawn=subprocess.Popen) -> object | None`
    - argv는 `[sys.executable, '-I', '-u', <HERE>/worker.py, '--data-dir', root, '--map-postings']`다. 작업자가 판의 venv python3로 돌므로(D5) 자식도 같은 python3다.
    - env는 `os.environ`에서 `GITHUB_SECRETS`를 뺀 것이다. `ANTHROPIC_API_KEY`·`LV_LLM_ENABLED`·`LV_BACKEND_URL`은 그대로 간다. `stdin=DEVNULL`이고, stdout·stderr는 물려받아 journal로 간다.
    - `OSError`면 로그를 남기고 None이다.
    - 로그: `줄 매핑을 띄움(pid N, LLM 켜짐 yes|no, LLM 키 yes|no)`. 값은 찍지 않는다.
  - `_mapper_start(root, args) -> object | None`: `--once`·`--self-check`·`LV_MAP_POSTINGS=off`(대소문자 무시)이면 None, 아니면 `start_mapping(root)`.
  - `_mapper_reap(proc) -> object | None`: `proc.poll()`이 None이 아니면 `줄 매핑 끝(종료 코드 N)`을 남기고 None, 아니면 proc.
  - `_mapper_stop(proc)`: 아직 돌면 `terminate()`한다. systemd에서는 cgroup이 함께 끝낸다.
  - `_run`(반복 모드): `recover(dirs)` 다음에 `_mapper_start`로 띄운다. 기다리지 않고 바로 요청을 처리한다. 고리를 돌 때마다 `_mapper_reap`으로 거둔다. `finally`에서 `_mapper_stop` 다음 잠금을 닫는다.
  - `_map(args) -> int`: `mapping.run(abspath(data_dir), retry_failed=args.retry_failed)`을 부르고 보고서 수를 한 줄로 남긴다. `Busy`이면 1이다.
  - `self_check`: Linguist 점검 다음에 `defs.load(os.path.join(code_dir, 'defs', 'techs.json'))`을 부른다. `DefsError`·`OSError`이면 `정의 파일이 맞지 않습니다: defs/techs.json`이다. 잘못된 정의가 배포되지 않게 한다.

- [ ] **Step 1: 실패하는 시험 쓰기.** 아래 도우미 넷은 지금 `test_worker.py`에 없다. 이 파일에 새로 두고 한 줄씩 이렇게 정한다.
  - `FakeProc(running=True, rc=0)`: `pid`는 4242, `poll()`은 running이면 None이고 아니면 rc다. `terminate()`는 `terminated`(처음 0)를 1 늘린다.
  - `held_lock(path)`: `open(path, 'a')`로 연 파일을 `fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)`로 잡고 있는 context manager다(`contextlib.contextmanager`, 벗어나면 파일을 닫아 푼다. 기존 `test_second_worker_on_same_data_dir_stops`의 잠금과 같은 방식).
  - `REPORT`: `mapping.run` 대신 돌려줄 합성 보고서 dict다(A9 보고서의 칸 REPORT_KEYS·LLM_KEYS를 모두 갖고 수는 0, `run.complete` 참, 줄 글 없음).
  - `rec`: 시험 안에서 `rec = Rec()`로 새로 만드는 spawn 기록기다. 부를 때마다 `(argv, kwargs)`를 `rec.calls`에 붙이고 `FakeProc()`을 돌려준다.
  ```python
  def test_loop_starts_mapping_once_without_waiting(self):   # Review Focus 3
      name = self.put(new_job()); proc = FakeProc(running=True)
      rc, calls, logs = self.main(stop_after_sleeps=1, start=lambda root: proc)
      self.assertEqual(self.mapping_calls, [self.root]); self.assertEqual(self.job_file(name)['status'], 'done')
      self.assertEqual(proc.terminated, 1)                    # 끝날 때 아직 돌던 매핑을 끝냄
  def test_mapper_reaped_when_done(self):                     # FakeProc.poll() == 0 → 로그 '줄 매핑 끝(종료 코드 0)', terminate 0번
  def test_once_selfcheck_and_off_switch_do_not_start(self):  # --once / --self-check / LV_MAP_POSTINGS=off → start_mapping 0번
  def test_start_mapping_argv_and_env(self):
      rec = Rec()
      with mock.patch.dict(os.environ, {'LV_GITHUB_TOKEN': FAKE_TOKEN, 'ANTHROPIC_API_KEY': 'sk-test-fake',
                                        'LV_LLM_ENABLED': 'on', 'LV_BACKEND_URL': 'http://127.0.0.1:9'}), \
           self.assertLogs('worker', 'INFO') as logs:
          worker.start_mapping(self.root, spawn=rec)
      argv, kw = rec.calls[0]
      self.assertEqual(argv, [sys.executable, '-I', '-u', WORKER, '--data-dir', self.root, '--map-postings'])
      self.assertNotIn('LV_GITHUB_TOKEN', kw['env'])
      self.assertEqual((kw['env']['ANTHROPIC_API_KEY'], kw['env']['LV_LLM_ENABLED']), ('sk-test-fake', 'on'))
      self.assertIs(kw['stdin'], subprocess.DEVNULL)
      self.assertIn('LLM 켜짐 yes, LLM 키 yes', '\n'.join(logs.output)); self.assertNotIn('sk-test-fake', '\n'.join(logs.output))
  def test_start_mapping_spawn_error_logged(self):            # spawn이 OSError → None, 오류 로그, 반복은 계속(요청 처리됨)
  def test_map_postings_runs_without_worker_lock(self):
      with held_lock(os.path.join(self.root, '.worker.lock')), mock.patch('mapping.run', return_value=REPORT) as run:
          self.assertEqual(worker.main(['--data-dir', self.root, '--map-postings']), 0)
          self.assertEqual(worker.main(['--data-dir', self.root, '--map-postings', '--retry-failed']), 0)
      self.assertEqual([c.kwargs['retry_failed'] for c in run.call_args_list], [False, True])
  def test_map_postings_busy_returns_1(self):                 # mapping.run이 mapping.Busy → 1
  def test_map_postings_rejects_bad_combos(self):             # ['--retry-failed'] / ['--map-postings', '--once'] /
                                                              # ['--map-postings', '--self-check'] → SystemExit(2)
  def test_self_check_reports_bad_defs(self):                 # 서비스 임시 사본의 defs/techs.json을 '{'로 → rc 1,
                                                              # 출력에 '자체 점검 실패: 정의 파일이 맞지 않습니다: defs/techs.json'
  ```
  `MainTest.main()`을 바꾼다: 인자 `start=None`을 받는다. `mock.patch.object(worker, 'start_mapping', fake)`로 `fake(root)`가 `self.mapping_calls.append(root)`를 하고 `start(root)` 또는 None을 돌려준다.
- [ ] **Step 2: 돌려서 실패 확인.** `python3 -m unittest discover -s lv-stat/service/tests -p 'test_worker.py' -v` → FAIL(`AttributeError: ... 'start_mapping'`, `unrecognized arguments: --map-postings`).
- [ ] **Step 3: 구현.** 위 시그니처대로 쓰고 CONTRACT.md `## 작업자 실행`에 넷을 적는다.
  1. 매핑은 작업자가 시작할 때(배포·다시 시작) 자식 프로세스로 한 번 돈다(작업자와 같은 python3). 분석 대기열을 막지 않는다. 시작할 때마다 cause가 UNAVAILABLE인 줄(`llm_off`·`no_key` 등, LLM을 쓸 수 있게 됐을 때)과 시도가 3번 미만인 failed 줄을 다시 보낸다(줄 기록의 `attempts`, 설계 5.2 '줄마다 최대 3번'). 주기 확인은 없다.
  2. 손으로 돌리기(서버에 접속할 수 있는 사람, README): 보통은 작업자를 다시 시작하면 된다(시작 매핑). 시도 3번을 다 쓴 failed 줄까지 보내려면 작업자를 멈추고, 작업자 환경 파일을 읽은 채로 `<base>/current/venv/bin/python3 -I -u <base>/current/service/worker.py --data-dir <dir> --map-postings --retry-failed`(venv가 없는 판이면 시스템 python3. 이때는 원인 `no_sdk`로 규칙만)를 돌린 뒤 작업자를 다시 켠다. 작업자를 멈추는 까닭은 메모리 한도다(작업자 유닛 512MB, 서버 사용 가능 약 751MB). 매핑 잠금 `.mapping.lock`은 `.worker.lock`과 따로라 잠금 때문은 아니다. 다른 매핑이 돌고 있으면 종료 코드 1이다. GitHub 수동 워크플로는 두지 않는다(`workflow_dispatch`는 기본 브랜치 main에 있는 워크플로만 돌고, main은 건드리지 않는다).
  3. 환경 변수: `LV_BACKEND_URL`, `LV_LLM_ENABLED`(`on`일 때만 LLM), `ANTHROPIC_API_KEY`, `LV_MAP_POSTINGS=off`(시작 때 매핑 끔)
  4. 「Claude 임시값」: 상세 간격 1초, 한 번 실행 상한 60분, 연속 실패 5번이면 멈춤, 한 번에 20줄. 줄마다 시도 3번은 설계 값이다.
- [ ] **Step 4: 돌려서 통과 확인.** `python3 -m unittest discover -s lv-stat/service/tests -v` 전체 → `OK`(3.10 포함). `python3 -I lv-stat/service/worker.py --self-check --data-dir <임시 폴더>` → `OK`.
- [ ] **Step 5: 커밋.** `git add lv-stat/service/worker.py lv-stat/service/tests/test_worker.py lv-stat/service/CONTRACT.md` 다음 `feat(lv-stat): 작업자 시작 때와 --map-postings로 공고 줄 매핑` + 끝줄.

---


---

## 파트 B — 작업자: 기술별 LV (Python, `lv-stat/service/`)

이 파트 공통
- s2 모듈은 불러올 때 작업 폴더(`LV_S2_HOME`)를 정한다. 그래서 s2 코드(새 파일 포함)를 부르는 시험은 늘 새 하위 프로세스(`python3 -I -B`, 환경은 PATH와 임시 `LV_S2_HOME`만)로 돌린다. 부를 때마다 `s2/` 코드 폴더가 그대로인지 본다(`test_s2_port.code_tree`, test_calc와 같은 방식).
- 같은 프로세스에서 시험하는 것은 두 가지뿐이다. 하나는 순수 모듈이다: `s2/depnames.py`, 그리고 `s2/techtags.py`의 순수 함수·상수(맨 위에서 depnames만 부름). 다른 하나는 s2 밖 모듈(`defs`·`lines`·`phase2`)이다. analyze·phase2를 같은 프로세스에서 부르는 시험 파일은 test_analyze의 `setUpModule`처럼 임시 `LV_S2_HOME`으로 s2lib를 먼저 불러 둔다.
- 합성 레포·합성 정의 파일·지어낸 줄만 쓴다. 공고 글·지인 계정은 시험·커밋에 넣지 않는다.
- 계획 글·코드·시험 글에 특수 공백 글자(U+00A0·U+1680·U+2000~U+200B·U+2028·U+2029·U+202F·U+205F·U+3000·U+FEFF)를 날 글자로 넣지 않는다. 꼭 써야 하면 이스케이프로 쓴다(R40). 이 파트의 글과 시험에는 그런 글자가 없다.
- 픽스처가 지금 2단계 규칙에 걸리지 않으면 규칙이 아니라 픽스처를 고친다(설계 3장: 규칙·임계치는 그대로).
- s2 고침은 설계 3장 5가지 중 어느 것인지 작업 이름에 적는다(고침 1 꼬리표 · 2 레포별 날짜 · 3 다시 세기 재료 · 4 백엔드 가상 사람 · 5 모바일 프론트). `calc.py`·`s2_final.py`는 고치지 않는다.
- 고칠 곳은 함수·변수·절 이름으로 찾는다. 앞 작업이 같은 파일을 고치므로 줄 번호는 쓰지 않는다(R24).
- 정의 파일은 A1 `defs.load(path=None) -> Defs`로만 읽는다. `Defs`에서는 `.techs`·`.kinds`·`.canonical()`·`.detectable_names()`·`.languages()`·`.dict_version`만 쓴다(R4). 합성 정의(`s2fixture.MINI_DEFS`, B8)는 A 꼴이고 `defs.validate`를 지난다.
- 픽스처 함수의 `prefix`는 커밋 제목 앞말(`<prefix> init`)이다. cat_prog_deploy가 같은 (시각, 제목)을 레포가 달라도 한 번만 세므로 레포마다 다르게 준다. `folder=""`를 주면 모든 경로 앞에 `<folder>/`를 붙인다(모노레포 시험).
- 시험 명령(R7):
  - `시험(<파일>)` = `python3 -m unittest discover -s lv-stat/service/tests -p '<파일>' -v`
  - '3.10' = 같은 명령을 `$(uv python find 3.10) -m unittest …`로 돌린 것
  - '전체' = `python3 -m unittest discover -s lv-stat/service/tests -v`


### Task 16 (B1): 기간 변수에 레포별 날짜 남기기 (고침 2)

**Files:**
- Create: `lv-stat/service/tests/s2fixture.py`
- Modify:
  - `lv-stat/service/s2/cat_prog_deploy.py`: `_new_lang`, `extract_prog`의 커밋 고리 중 `rec['dates'].add(c['date_kst'])` 하는 곳, `variables[f'prog.period:{lg}']` 기록
  - `lv-stat/service/s2/cat_db.py`: `V_PERIOD` 기록과 그 재료 `pdates['A']`
  - `lv-stat/service/s2/cat_de.py`: `period_of`, 그것을 부르는 `p1`·`p2`·`p3` 세 곳, `f'{CAT}.period'` 기록
- Test: `lv-stat/service/tests/test_s2_dates.py`

**Interfaces:**
- Consumes: `test_s2_port`의 `CODE`, `OWN_EMAIL`, `OTHER_EMAIL`, `base_env`, `code_tree`, `git_run`.
- Produces:
  - 변수 기록 칸 `dates_by_repo: {<레포 키>: ["YYYY-MM-DD", ...]}`
    - 넣는 변수: `prog.period:<언어>`, `database.period`, `dataeng.period`
    - 값: 그 변수 값에 든 내 커밋 작성일(KST). 정렬하고 중복 없음.
    - `value`·`by_repo`는 그대로다. `value == s2lib.duration_days(모든 레포 날짜의 합집합)`이다.
  - `s2fixture`의 이름:
    - `OWN`, `OTHER`(이메일)
    - `EXTRACTORS`(analyze.EXTRACTORS와 같은 7개)
    - `PROBE_CALC`(test_calc와 같은 글)
    - `build_person(tmp, repos, login="tester") -> str`(home)
    - `run_s2(home, script, *args, pid="P01") -> str`(stdout). rc 0과 코드 폴더가 그대로인지 확인한다.
    - `probe(home, code, *argv) -> object`: `python3 -I -B -c code CODE *argv`의 stdout JSON
    - `run_rules(home, pid="P01", final=True)`: 추출기 7개를 돌리고, final이면 `s2_final.py`도
    - `out_json(home, name, pid="P01") -> dict`(`<home>/out/<pid>/<name>`)
  - `build_person`의 `repos` 모양과 동작:
    - `repos = [(이름, [(이메일, 제목, {경로: 글 | None(지움)}, "YYYY-MM-DD"), ...]), ...]`
    - 레포 키는 `"%02d-%s" % (i + 1, 이름)`, 커밋 시각은 그날 `10:00:00+09:00`이다.
    - 원격 `<tmp>/src/<키>`(main)를 만들어 `<home>/repos/<키>`로 `git clone -q --no-checkout` 한다.
    - 커밋 목록 자리에 `("copy", "<앞 레포 이름>")`을 주면 그 원격을 한 번 더 받는다(첫 커밋이 같은 사본 = 같은 프로젝트).
    - `people.json`(prs·has_develop·has_dev·evidence 거짓)을 쓰고 `s2_index.py P01`을 `LV_GITHUB_OFFLINE=1`로 돌린다.

- [ ] **Step 1: 실패하는 시험** — `s2fixture.py`(시험 도구)를 쓰고 `test_s2_dates.py` class `RepoDatesTest`:
```python
API = [(OWN, "api init", {"app.py": "A = 1\n", "schema.sql": "CREATE TABLE item (id INT);\n", "dags/etl.py": "X = 1\n"}, "2026-01-03"),
       (OTHER, "api theirs", {"other.py": "O = 1\n", "schema.sql": "CREATE TABLE item (id INT, o INT);\n"}, "2026-01-05"),
       (OWN, "api more", {"app.py": "A = 2\n", "schema.sql": "CREATE TABLE item (id INT, o INT, n INT);\n", "dags/etl.py": "X = 2\n"}, "2026-01-10")]
WEB = [(OWN, "web init", {"web.py": "B = 1\n", "db/schema.sql": "CREATE TABLE t (id INT);\n", "dags/load.py": "Y = 1\n"}, "2026-03-01"),
       (OWN, "web more", {"web.py": "B = 2\n", "db/schema.sql": "CREATE TABLE t (id INT, n INT);\n", "dags/load.py": "Y = 2\n"}, "2026-03-05")]
WANT = {"01-api": ["2026-01-03", "2026-01-10"], "02-web": ["2026-03-01", "2026-03-05"]}
VARS = (("vars-prog.json", "prog.period:Python"), ("vars-db.json", "database.period"), ("vars-de.json", "dataeng.period"))

def test_dates_by_repo_union_is_period_value(self):
    home = build_person(self.tmp, [("api", API), ("web", WEB)])
    for script in ("cat_prog_deploy.py", "cat_db.py", "cat_de.py"):
        run_s2(home, script)
    for name, vid in VARS:
        rec = out_json(home, name)["variables"][vid]
        self.assertEqual(rec["dates_by_repo"], WANT, vid)     # 남의 커밋(1/5)은 없다
        self.assertEqual(rec["value"], 13, vid)               # 1/3~1/10 8일 + 3/1~3/5 5일(31일 넘게 비어 끊음)

def test_other_values_unchanged(self):
    ...같은 준비...
    self.assertEqual(out_json(home, "vars-db.json")["variables"]["database.period"]["by_repo"], {"01-api": 8, "02-web": 5})
    self.assertEqual(out_json(home, "vars-de.json")["variables"]["dataeng.period"]["by_repo"], {"01-api": 8, "02-web": 5})
    prog = out_json(home, "vars-prog.json")["variables"]
    self.assertIsNone(prog["prog.period:Python"]["by_repo"])
    self.assertEqual(prog["prog.commits:Python"]["by_repo"], {"01-api": 2, "02-web": 2})

def test_dates_kept_after_final(self):
    ...run_rules(home)...
    for name, vid in VARS:
        self.assertEqual(out_json(home, name.replace("vars-", "final-"))["variables"][vid]["dates_by_repo"], WANT)
```
- [ ] **Step 2:** `시험(test_s2_dates.py)` → FAIL `KeyError: 'dates_by_repo'`.
- [ ] **Step 3: 구현**
  - cat_prog_deploy
    - `_new_lang()`에 `dates_by_repo=collections.defaultdict(set)`을 더한다.
    - `rec['dates'].add(c['date_kst'])` 옆에서 `rec['dates_by_repo'][repo.key].add(c['date_kst'])`를 한다.
    - `prog.period:<lg>` 기록에 `dates_by_repo={k: sorted(v) for k, v in sorted(rec['dates_by_repo'].items())}`를 더한다.
  - cat_db: `V_PERIOD`에 `dates_by_repo={rk: sorted(str(x) for x in ds) for rk, ds in sorted(pdates['A'][1].items())}`를 더한다.
  - cat_de
    - `period_of`가 `(일수, by_repo, 커밋 수, dates_by_repo)`를 돌려준다.
    - 부르는 세 곳이 넷째 값을 받는다.
    - `f'{CAT}.period'`에는 p1의 것을 쓴다.
  - 세 파일 머리 설명에 한 줄을 더한다: `2판 고침 2(2026-11-28): 기간 변수에 레포별 날짜(dates_by_repo)를 남긴다. 값은 그대로.`
- [ ] **Step 4:** 같은 명령 → PASS(3개). 3.10으로도 PASS. 전체 PASS.
- [ ] **Step 5:** `git add lv-stat/service/tests/s2fixture.py lv-stat/service/tests/test_s2_dates.py lv-stat/service/s2/cat_prog_deploy.py lv-stat/service/s2/cat_db.py lv-stat/service/s2/cat_de.py` → `git commit -m "feat(lv-stat): 기간 변수에 레포별 날짜를 남김(2판 고침 2)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 17 (B2): AI 연동·기법·기능의 레포별 목록 (고침 3)

**Files:**
- Modify: `lv-stat/service/s2/cat_ai.py`
  - 연동: `extract`의 연동 고리에서 레포마다 모으는 쌍 `rp`와 `by_repo_int`
  - 기법: `tech_by_repo`
  - 기능: `for kind, key in real:` 고리와 `feats_A`
- Test: `lv-stat/service/tests/test_s2_ai_lists.py`

**Interfaces:**
- Consumes: B1 `s2fixture.build_person`, `run_s2`, `out_json`.
- Produces(cat_ai 변수 기록, 마무리 뒤에도 남음):
  - `ai.integrations.pairs_by_repo: {repo: ["<제공자>/<종류>", ...]}`: 내 호출이 있는 레포만, 정렬.
  - `ai.integrations.parts.local_pairs: [...]`: local 모델 쌍.
  - `ai.techniques.techs_by_repo: {repo: [기법 id, ...]}`: 규칙이 확정한 내 줄 기법. 이름은 `cat_ai_rules.TECH_LLM`·`TECH_ML`의 이름이다.
  - `ai.features.features_by_repo: {repo: [h8 키, ...]}`
    - 그 레포에서 찾은 (프로젝트, 종류, 진입점) 키를 모두 넣는다(처음 센 레포만이 아님).
    - 키는 `h8('|'.join(map(str, fk)))`다.
  - 성질(LLM 끔, 규칙 값):
    - `|∪pairs_by_repo| == ai.integrations.value`
    - `∪techs_by_repo == llm_list ∪ ml_list`
    - `|∪features_by_repo| == ai.features.value`

- [ ] **Step 1: 실패하는 시험** — class `AiListsTest`:
```python
BOT = [(OWN, "bot init", {"bot.py": "import openai\nfrom fastapi import FastAPI\n\nclient = openai.OpenAI()\napp = FastAPI()\n\n\n"
        "def ask(q):\n    return client.chat.completions.create(model='m', messages=[{'role': 'user', 'content': q}])\n\n\n"
        "@app.get('/ask')\ndef route(q: str):\n    return ask(q)\n"}, "2026-01-03")]
ML = [(OWN, "ml init", {"train.py": "from sklearn.model_selection import train_test_split\nfrom sklearn.ensemble import RandomForestClassifier\n\n\n"
       "def fit(X, y):\n    X_train, X_test, y_train, y_test = train_test_split(X, y)\n    return RandomForestClassifier().fit(X_train, y_train)\n"}, "2026-01-04")]
union = lambda by_repo: {x for xs in by_repo.values() for x in xs}

def test_lists_match_values(self):
    home = build_person(self.tmp, [("bot", BOT), ("ml", ML)]); run_s2(home, "cat_ai.py"); run_s2(home, "s2_final.py")
    V = out_json(home, "final-ai.json")["variables"]
    ints, tech, feat = V["ai.integrations"], V["ai.techniques"], V["ai.features"]
    self.assertEqual(ints["pairs_by_repo"], {"01-bot": ["OpenAI/chat"]})
    self.assertEqual(ints["parts"]["local_pairs"], [])
    self.assertEqual(len(union(ints["pairs_by_repo"])), ints["value"])
    self.assertEqual(union(tech["techs_by_repo"]), set(tech["parts"]["llm_list"]) | set(tech["parts"]["ml_list"]))
    self.assertIn("model_training", tech["techs_by_repo"]["02-ml"])
    self.assertEqual(list(feat["features_by_repo"]), ["01-bot"])
    self.assertEqual(len(union(feat["features_by_repo"])), feat["value"])

def test_same_project_listed_in_both_repos_counted_once(self):
    home = build_person(self.tmp, [("bot", BOT), ("bot2", ("copy", "bot"))]); ...
    self.assertEqual(ints["pairs_by_repo"], {"01-bot": ["OpenAI/chat"], "02-bot2": ["OpenAI/chat"]})
    self.assertEqual(ints["value"], 1)
    self.assertEqual(feat["features_by_repo"]["01-bot"], feat["features_by_repo"]["02-bot2"])
    self.assertEqual(feat["value"], 1)
```
- [ ] **Step 2:** `시험(test_s2_ai_lists.py)` → FAIL `KeyError: 'pairs_by_repo'`.
- [ ] **Step 3: 구현**
  - 연동: 레포마다 모으는 `rp`를 `pairs_repo[rs.repo.key]`에 둔다. `s.get('local')`인 쌍을 `local_keys`에 모은다. 기록에 두 칸을 더한다.
  - 기법: 이미 있는 `tech_by_repo`를 `techs_by_repo={k: sorted(v) ...}`로 쓴다.
  - 기능: `real`의 키마다(처음 센 것인지와 관계없이) `feats_repo[rs.repo.key].add(h8(...))`를 한다.
  - 값·상태·대상 목록은 그대로 둔다.
  - 머리 설명에 `2판 고침 3: 레포별 목록` 한 줄을 더한다.
- [ ] **Step 4:** → PASS(2개), 3.10 PASS, 전체 PASS.
- [ ] **Step 5:** `git add lv-stat/service/s2/cat_ai.py lv-stat/service/tests/test_s2_ai_lists.py` → `git commit -m "feat(lv-stat): AI 연동·기법·기능의 레포별 목록을 남김(2판 고침 3)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 18 (B3): 프론트 API 키의 레포별 목록 (고침 3)

**Files:**
- Modify:
  - `lv-stat/service/s2/cat_fe.py`
    - `extract`의 웹 API 키 고리: `repo_keys`와 `by_repo['api_calls'][repo.key] = len(repo_keys)`
    - 데이터 송수신 고리
    - `api_calls`·`data_io` 변수 기록(`key_hashes` 옆)
  - `lv-stat/service/tests/s2fixture.py`: `react_web` 더함
- Test: `lv-stat/service/tests/test_s2_fe_lists.py`

**Interfaces:**
- Consumes: B1 s2fixture.
- Produces:
  - 키 칸 셋. 해시는 지금 `key_hashes`와 같은 `sha8('|'.join(map(str, key)))`다.
    - `api_calls.keys_by_repo: {repo: [sha8 키]}`: 웹 화면 키(BaaS 포함). 그 키에 내 호출이 있는 레포마다 넣는다.
    - `api_calls.external_keys_by_repo: {repo: [sha8 키]}`: 그중 `external` 참인 키.
    - `data_io.keys_by_repo: {repo: [sha8 키]}`: 규칙이 ok로 본 키. 그 키를 처음 센 레포에 넣는다.
  - 성질: `∪api_calls.keys_by_repo == set(key_hashes)`, `|∪data_io.keys_by_repo| == data_io.value`(규칙 값).
  - `s2fixture.react_web(prefix="web", date="2026-02-01", folder="")`: `package.json`(`{"dependencies": {"react": "18.2.0", "next": "14.2.0"}}`)과 아래 `src/pages/Home.jsx`를 내 커밋 하나로 넣는다.
```js
import { useState } from 'react';

export default function Home() {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const load = async () => {
    setLoading(true);
    try {
      await fetch('/api/items');
    } catch (e) {
      setError('실패');
    } finally {
      setLoading(false);
    }
  };
  const weather = () => fetch('https://api.open-meteo.com/v1/forecast');
  return (
    <div>
      {loading && <p>로딩</p>}
      {error && <p>{error}</p>}
      <button onClick={load}>a</button>
      <button onClick={weather}>b</button>
    </div>
  );
}
```
- [ ] **Step 1: 실패하는 시험** — class `FeListsTest`:
```python
def test_key_lists_match_values(self):
    home = build_person(self.tmp, [("web", react_web())]); run_s2(home, "cat_fe.py"); run_s2(home, "s2_final.py")
    V = out_json(home, "final-fe.json")["variables"]
    api, dio = V["api_calls"], V["data_io"]
    self.assertEqual(api["value"], 2)
    self.assertEqual(sorted(api["keys_by_repo"]["01-web"]), sorted(api["key_hashes"]))
    self.assertEqual(len(api["external_keys_by_repo"]["01-web"]), 1)
    self.assertLessEqual(set(api["external_keys_by_repo"]["01-web"]), set(api["key_hashes"]))
    self.assertEqual(len({h for hs in dio["keys_by_repo"].values() for h in hs}), dio["value"])

def test_same_project_keys_listed_in_both_repos(self):
    home = build_person(self.tmp, [("web", react_web()), ("web2", ("copy", "web"))]); ...
    self.assertEqual(api["keys_by_repo"]["01-web"], api["keys_by_repo"]["02-web2"])
    self.assertEqual(api["value"], 2)
```
- [ ] **Step 2:** `시험(test_s2_fe_lists.py)` → FAIL `KeyError: 'keys_by_repo'`.
- [ ] **Step 3: 구현**
  - 레포 고리 끝(`by_repo['api_calls'][repo.key] = len(repo_keys)`)에서 그 레포의 `repo_keys`를 해시로 `keys_repo[repo.key]`에 둔다. external인 것은 `ext_repo[repo.key]`에도 둔다.
  - ok인 송수신 줄마다 `dio_repo[r['repo']].add(해시)`를 한다.
  - 세 칸을 기록에 더한다(빈 레포는 넣지 않음). 값·상태는 그대로 둔다.
- [ ] **Step 4:** → PASS(2개), 3.10, 전체 PASS.
- [ ] **Step 5:** `git add lv-stat/service/s2/cat_fe.py lv-stat/service/tests/s2fixture.py lv-stat/service/tests/test_s2_fe_lists.py` → `git commit -m "feat(lv-stat): 프론트 API 키의 레포별 목록을 남김(2판 고침 3)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 19 (B4): 모바일 앱 코드를 프론트엔드 앱에 넣기 (고침 5)

**Files:**
- Modify:
  - `lv-stat/service/s2/cat_fe.py`
    - `mobile_keys.add` 하는 세 곳
    - 이벤트: `ev_rows`·`web_ev`·`mob_ev`·`ev_count`·`ev_inst`
    - 값 정리: `keys_web`·`mobile_only`와 `api_calls`·`data_io`·`events` 기록
    - `st['mobile']` 기록
    - `finalize`
  - `lv-stat/service/tests/s2fixture.py`: `rn_app` 더함
- Test: `lv-stat/service/tests/test_s2_fe_mobile.py`

**Interfaces:**
- Consumes: B3 `keys_by_repo`, s2fixture.
- Produces:
  - `api_calls.value = |웹 키 ∪ 모바일 키|`: 지금 alternatives의 '모바일 포함' 값이다.
  - `api_calls.mobile_keys_by_repo: {repo: [sha8 키]}`: 내 줄의 키. RN·Expo 파일의 HTTP·BaaS 키와 Flutter·Android·iOS `mobile_scan` 키다.
  - `events.value = ev_count(웹 + 모바일, 'A')`. `events.by_repo`도 모바일을 포함한다.
  - `data_io`
    - 웹 키가 0개이고 모바일 키가 1개 이상이면 `value None`, `state 'unknown_mobile'`이다. 부록 A 12번이 모바일 송수신은 재지 않는다고 하므로 모름이다.
    - `finalize`는 이 상태에서 LLM이 더한 값이 없으면 None을 그대로 둔다.
    - 그 밖은 지금 그대로다.
  - `stats.mobile.repos: [repo...]`: 내 줄이 있는 모바일 앱 코드 파일(`ff.mobile` 또는 `ff.kind == 'mobile'`)이 있는 레포, 정렬.
  - definition·notes의 '모바일 값에 안 넣음' 글을 바꾼다: '모바일 앱 코드 포함(2판 고침 5, 2026-11-26 결정). 모바일 데이터 송수신은 재지 않아 모름'.
  - `s2fixture.rn_app(prefix="app", date="2026-02-02", folder="")`의 파일:
    - `package.json`: `{"dependencies": {"react-native": "0.74.0", "expo": "51.0.0"}}`
    - `app.json`: `{"expo": {"name": "app"}}`
    - `App.js`: `import React from 'react';\nimport { Button } from 'react-native';\n\nexport default function App() {\n  const go = () => fetch('/v1/items');\n  return <Button onPress={go} title="go" />;\n}\n`
- [ ] **Step 1: 실패하는 시험** — class `FeMobileTest`:
```python
def test_mobile_keys_and_events_counted(self):
    home = build_person(self.tmp, [("web", react_web()), ("app", rn_app())]); run_s2(home, "cat_fe.py"); run_s2(home, "s2_final.py")
    fe = out_json(home, "final-fe.json"); V = fe["variables"]
    self.assertEqual(V["api_calls"]["value"], 3)                                   # 웹 2 + 앱 1
    self.assertEqual(list(V["api_calls"]["mobile_keys_by_repo"]), ["02-app"])
    self.assertEqual(V["events"]["value"], 3)                                      # onClick 2 + onPress 1
    self.assertEqual(V["events"]["by_repo"], {"01-web": 2, "02-app": 1})
    self.assertEqual(fe["stats"]["mobile"]["repos"], ["02-app"])

def test_mobile_only_data_io_is_unknown(self):
    home = build_person(self.tmp, [("app", rn_app())]); run_s2(home, "cat_fe.py"); run_s2(home, "s2_final.py")
    dio = out_json(home, "final-fe.json")["variables"]["data_io"]
    self.assertIsNone(dio["value"]); self.assertEqual(dio["state"], "unknown_mobile")
    F = probe(home, PROBE_CALC, "P01")["F"]
    self.assertEqual((F["lv"], F["unknown"]), (1.0, 1))                           # API 1(→1)·이벤트 1(→1), 송수신 모름

def test_web_only_unchanged(self):
    home = build_person(self.tmp, [("web", react_web())]); ...
    self.assertEqual((V["api_calls"]["value"], V["events"]["value"]), (2, 2))
    self.assertIsInstance(V["data_io"]["value"], int)
    self.assertEqual(fe["stats"]["mobile"]["repos"], [])
```
- [ ] **Step 2:** `시험(test_s2_fe_mobile.py)` → FAIL(`api_calls.value` 2 ≠ 3, `KeyError: 'mobile_keys_by_repo'`).
- [ ] **Step 3: 구현**
  - `mobile_keys.add` 하는 세 곳에서 `mobile_repo[repo.key].add(해시)`를 같이 한다.
  - 값은 `keys_web`과 `mobile_keys`의 합집합으로 낸다.
  - `events`는 `ev_rows` 전체로 값·by_repo를 낸다. `ev_inst`의 '모바일(B-10)' 제외도 뺀다.
  - `data_io` 규칙은 위 그대로다.
  - 머리 설명의 `B-10` 줄을 고침 5로 바꾼다.
- [ ] **Step 4:** → PASS(3개), 3.10, 전체 PASS.
- [ ] **Step 5:** `git add lv-stat/service/s2/cat_fe.py lv-stat/service/tests/s2fixture.py lv-stat/service/tests/test_s2_fe_mobile.py` → `git commit -m "feat(lv-stat): 모바일 앱 코드를 프론트엔드 앱에 넣음(2판 고침 5)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 20 (B5): 배포 근거의 대상 이름 — 클라우드 나누기 (고침 1)

**Files:**
- Modify: `lv-stat/service/s2/cat_prog_deploy.py`
  - `PAAS_FILES` 표 뒤에 `PROVIDERS`·`RULE_PROVIDERS`·`deploy_providers`를 둔다.
  - `scan_deploy_repo` 끝의 `return dict(items=…)` 앞에서 항목마다 `providers`를 단다.
- Test: `lv-stat/service/tests/test_s2_deploy_providers.py`

**Interfaces:**
- Consumes: B1 s2fixture.
- Produces:
  - `deploy_providers(rule: str, line: str) -> list[str]`(정렬·고유)
  - 배포 항목(`stats.repos[k].items[]`)의 칸 `providers: [원어 이름]`. cls가 deploy·disabled·other-ci·pages인 항목만 채우고 그 밖은 `[]`다.
  - 근거 분류·센 값은 그대로다.
  - 이름은 정의 파일의 이름·별칭이어야 한다(A3 팀 사전, 그리고 R17로 A4가 O 기술로 더한 Heroku·Netlify·Render·Railway·Fly.io·DigitalOcean·Elastic Beanstalk·Amplify·App Runner·Helm·Dokku·CapRover·Koyeb, R38의 AWS CDK, R30의 Firebase Hosting). 맞는지는 B8 `test_real_defs_resolve_native_names`가 본다.
  - Firebase 배포 근거(`paas.firebase`: firebase.json의 hosting·functions, `firebase deploy`)의 이름은 `Firebase Hosting`(O)이다. `Firebase`(F·D)는 B5가 내지 않는다(R30).
- [ ] **Step 1: 실패하는 시험** — class `DeployProvidersTest`:
```python
CASES = [("deploy.wf.uses.cloud-deploy-action@spike1", "      - uses: aws-actions/amazon-ecs-deploy-task-definition@v1", ["AWS", "ECS"]),
         ("deploy.wf.cmd.cloud-deploy@spike1", "        run: aws lambda update-function-code --function-name f", ["AWS", "Lambda"]),
         ("deploy.wf.cmd.cloud-deploy@spike1", "        run: aws s3 sync dist s3://bucket", ["AWS", "S3"]),
         ("deploy.wf.cmd.cloud-deploy@spike1", "        run: npx cdk deploy --all", ["AWS", "AWS CDK"]),
         ("deploy.wf.cmd.cloud-deploy@spike1", "        run: gcloud run deploy api --source .", ["GCP"]),
         ("deploy.wf.uses.cloud-deploy-action@spike1", "      - uses: azure/webapps-deploy@v2", ["Azure"]),
         ("deploy.paas.vercel@spike1", "{", ["Vercel"]),
         ("deploy.paas.firebase@spike1", '  "hosting": {', ["Firebase Hosting"]),
         ("deploy.wf.cmd.paas-cli@spike1", "        run: npx firebase deploy --only hosting", ["Firebase Hosting"]),
         ("deploy.wf.cmd.paas-cli@spike1", "        run: npx wrangler deploy", ["Cloudflare"]),
         ("deploy.wf.cmd.k8s-apply@spike1", "        run: kubectl apply -f k8s/", ["Kubernetes"]),
         ("deploy.wf.cmd.k8s-apply@spike1", "        run: helm upgrade api ./chart", ["Helm", "Kubernetes"]),
         ("deploy.wf.cmd.iac-apply@spike1", "        run: terraform apply -auto-approve", ["Terraform"]),
         ("deploy.wf.cmd.ssh-scp-rsync@spike1", "        run: rsync -avz dist/ u@h:/srv", [])]
PROBE = "import json, sys; sys.path.insert(0, sys.argv[1]); import cat_prog_deploy as C; print(json.dumps([C.deploy_providers(r, t) for r, t in json.loads(sys.argv[2])]))"

def test_provider_table(self):
    self.assertEqual(probe(self.home, PROBE, json.dumps([(r, t) for r, t, _ in CASES])), [w for _, _, w in CASES])

def test_items_carry_providers_and_counts_unchanged(self):
    WF = "name: deploy\non: push\njobs:\n  deploy:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n      - uses: aws-actions/amazon-ecs-deploy-task-definition@v1\n        with:\n          cluster: c\n"
    home = build_person(self.tmp, [("ops", [(OWN, "ops wf", {".github/workflows/deploy.yml": WF}, "2026-01-03")]),
                                   ("site", [(OWN, "site cfg", {"vercel.json": '{"version": 2}\n'}, "2026-01-04")])])
    run_s2(home, "cat_prog_deploy.py")
    dep = out_json(home, "vars-deploy.json")
    items = {k: [i for i in v.get("items", []) if i["cls"] == "deploy"] for k, v in dep["stats"]["repos"].items()}
    self.assertEqual([i["providers"] for i in items["01-ops"]], [["AWS", "ECS"]])
    self.assertEqual([i["providers"] for i in items["02-site"]], [["Vercel"]])
    self.assertEqual(dep["variables"]["deploy.repos"]["value"], 2)
```
- [ ] **Step 2:** `시험(test_s2_deploy_providers.py)` → FAIL(`AttributeError: module 'cat_prog_deploy' has no attribute 'deploy_providers'`).
- [ ] **Step 3: 구현** — 아래 표(「Claude 정의」, 2026-11-28)를 쓴다.
  - `scan_deploy_repo`가 끝에서 항목마다 `providers = deploy_providers(it['rule'], texts[path]의 it['line']번째 줄)`을 단다. cls가 위 넷이 아니거나 글이 없으면 `[]`다.
  - 머리 설명에 `2판 고침 1: 배포 근거마다 대상 이름(providers)` 한 줄을 더한다.
```python
PROVIDERS = [  # (정규식(대소문자 무시), 원어 이름). 근거 줄 글에 맞는 줄의 이름을 모두 합친다
    (r'aws-actions/amazon-ecs-deploy|\baws\s+ecs\s|\bcopilot\s+(svc|app|job)\s+deploy', ['AWS', 'ECS']),
    (r'aws-lambda-deploy|appleboy/lambda-action|\baws\s+lambda\s|\bsam\s+deploy', ['AWS', 'Lambda']),
    (r'\baws\s+s3\s+(sync|cp)\b', ['AWS', 'S3']),
    (r'beanstalk|\beb\s+deploy|\baws\s+elasticbeanstalk', ['AWS', 'Elastic Beanstalk']),
    (r'aws-cloudformation-github-deploy|\baws\s+cloudformation\s', ['AWS', 'CloudFormation']),
    (r'\bcdk\s+deploy', ['AWS', 'AWS CDK']), (r'\baws\s+amplify\s', ['AWS', 'Amplify']),
    (r'aws-actions/|\baws\s+(deploy|ssm|lightsail)\s', ['AWS']),
    (r'google-github-actions/|\bgcloud\s', ['GCP']),
    (r'\bazure/|\baz\s+(webapp|containerapp|functionapp|staticwebapp)\b', ['Azure']),
    (r'vercel', ['Vercel']), (r'netlify', ['Netlify']), (r'superfly/|\bfly(ctl)?\s+deploy', ['Fly.io']),
    (r'railway', ['Railway']), (r'render-deploy|api\.render\.com', ['Render']), (r'heroku', ['Heroku']),
    (r'firebase', ['Firebase Hosting']), (r'cloudflare/|\bwrangler\s', ['Cloudflare']),
    (r'serverless/github-action|\b(serverless|sls)\s+deploy', ['Serverless Framework']),
    (r'\bhelm\s+(upgrade|install)\b', ['Kubernetes', 'Helm']), (r'\bargocd\s+app\s+sync', ['Kubernetes', 'ArgoCD']),
    (r'\bkubectl\b|\bskaffold\s|azure/k8s-deploy', ['Kubernetes']),
    (r'\bterraform\s+apply\b|hashicorp/tfc-workflows', ['Terraform']), (r'\bpulumi\s+up\b|pulumi/actions', ['Pulumi']),
    (r'\bansible-playbook\b', ['Ansible']), (r'dokku', ['Dokku']), (r'caprover', ['CapRover']), (r'koyeb', ['Koyeb'])]
RULE_PROVIDERS = {'paas.vercel': ['Vercel'], 'paas.netlify': ['Netlify'], 'paas.fly': ['Fly.io'], 'paas.render': ['Render'], 'paas.railway': ['Railway'],
                  'paas.heroku-procfile': ['Heroku'], 'paas.heroku-yml': ['Heroku'], 'paas.heroku-appjson': ['Heroku'], 'paas.gae': ['GCP'],
                  'paas.do-app': ['DigitalOcean'], 'paas.amplify': ['AWS', 'Amplify'], 'paas.firebase': ['Firebase Hosting'], 'paas.apprunner': ['AWS', 'App Runner'],
                  'paas.cloudflare': ['Cloudflare'], 'cloud.serverless': ['Serverless Framework'], 'cloud.sam': ['AWS', 'Lambda'],
                  'cloud.eb-dockerrun': ['AWS', 'Elastic Beanstalk'], 'cloud.eb-ebextensions': ['AWS', 'Elastic Beanstalk'], 'cloud.codedeploy-appspec': ['AWS']}
# deploy_providers: 'deploy.<규칙>@…'의 <규칙>이 RULE_PROVIDERS에 있으면 그 이름, 아니면 줄 글에 맞는 PROVIDERS 이름 모두(합집합).
# ssh·scp·rsync·셀프 호스트·배포 스크립트 이름만은 대상을 모름 → [](부록 A 23번 「꼬리표」 EC2·NCP).
# paas.firebase(firebase.json의 hosting·functions)와 'firebase deploy'는 'Firebase Hosting'(O)을 낸다(부록 A 26번, R30). 'Firebase'(F·D)는 내지 않는다.
```
- [ ] **Step 4:** → PASS(2개), 3.10, 전체 PASS.
- [ ] **Step 5:** `git add lv-stat/service/s2/cat_prog_deploy.py lv-stat/service/tests/test_s2_deploy_providers.py` → `git commit -m "feat(lv-stat): 배포 근거마다 대상 이름을 남김(클라우드 나누기, 2판 고침 1)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 21 (B6): 백그라운드 작업 갈래 — 정해진 시간 실행·비동기 (고침 1, 부록 A 49번 '나눠야 함')

**Files:**
- Modify:
  - `lv-stat/service/s2/cat_backend_a.py`: `BG` 표 뒤에 `BG_SCHEDULE`, `was4`, `item_rec`의 상세 칸 튜플
  - `lv-stat/service/tests/s2fixture.py`: `express_api` 더함
- Test: `lv-stat/service/tests/test_s2_was4_branches.py`

**Interfaces:**
- Consumes: B1 s2fixture.
- Produces:
  - `backend.was.WAS4.detail_by_repo[repo].branches: ["async" | "schedule", ...]`
    - 점수가 1일 때만 둔다. 실패 처리까지 한 등록의 갈래이고, 정렬한다. 없으면 칸이 없다.
    - 점수·만점·상태는 그대로다.
  - `s2fixture.express_api(prefix="api", date="2026-02-03", routes=60, schedule=True, queue=True, fail=True, folder="")`
    - `package.json`: express·mongoose·node-cron·bull
    - `server.js`의 차례:
      1. `const express = require('express')`, `const mongoose = require('mongoose')`, `const cron = require('node-cron')`, `const Queue = require('bull')`
      2. `const Item = mongoose.model('Item', new mongoose.Schema({ name: String }))`, `const app = express()`
      3. `app.get('/items{i}', async (req, res) => { const rows = await Item.find(); res.json(rows); });`를 routes줄
      4. schedule이면 `cron.schedule('0 * * * *', async () => {` + 몸통 + `});`
      5. queue이면 `const q = new Queue('mail');` `q.process(async (job) => {` + 몸통 + `});`
      6. 끝에 `app.listen(3000);`
    - 몸통: fail이면 `try { await Item.deleteMany({ old: true }); } catch (e) { console.error(e); }`(줄을 나눠), 아니면 `await Item.deleteMany({ old: true });`.
- [ ] **Step 1: 실패하는 시험** — class `Was4BranchesTest`:
```python
def run_a(self, **kw):
    home = build_person(self.tmp, [("api", express_api(**kw))]); run_s2(home, "cat_backend_a.py"); run_s2(home, "s2_final.py")
    return out_json(home, "final-backend_a.json")["variables"]
def test_schedule_and_async(self):
    V = self.run_a()
    self.assertTrue(V["backend.gate"]["by_repo"]["01-api"]["pass_"])
    self.assertEqual(V["backend.was.WAS4"]["by_repo"]["01-api"]["score"], 1)
    self.assertEqual(V["backend.was.WAS4"]["detail_by_repo"]["01-api"]["branches"], ["async", "schedule"])
def test_schedule_only(self):
    self.assertEqual(self.run_a(queue=False)["backend.was.WAS4"]["detail_by_repo"]["01-api"]["branches"], ["schedule"])
def test_no_failure_handling_no_branch(self):
    w = self.run_a(fail=False)["backend.was.WAS4"]
    self.assertEqual(w["by_repo"]["01-api"]["score"], 0)
    self.assertNotIn("branches", w.get("detail_by_repo", {}).get("01-api", {}))
```
- [ ] **Step 2:** `시험(test_s2_was4_branches.py)` → FAIL `KeyError: 'branches'`.
- [ ] **Step 3: 구현**
  - 정규식을 더한다: `BG_SCHEDULE = re.compile(r'@Scheduled|TaskScheduler|@Cron|@Interval|@Timeout|cron\s*\.\s*schedule|CronJob|scheduleJob|agenda\s*\.\s*(define|every)|setInterval|BackgroundScheduler|BlockingScheduler|AsyncIOScheduler|add_job|@periodic_task|CELERY_BEAT_SCHEDULE|beat_schedule|@repeat_every')`
  - `was4`가 점수 1일 때 갈래를 남긴다: `res['branches'] = sorted({'schedule' if BG_SCHEDULE.search(mo.group(0)) else 'async' for (p, ln, m, mo) in regs if (p, ln) in {(g[0], g[1]) for g in good}})`
  - `item_rec`의 상세 칸 튜플에 `'branches'`를 더한다.
- [ ] **Step 4:** → PASS(3개), 3.10, 전체 PASS.
- [ ] **Step 5:** `git add lv-stat/service/s2/cat_backend_a.py lv-stat/service/tests/s2fixture.py lv-stat/service/tests/test_s2_was4_branches.py` → `git commit -m "feat(lv-stat): 백그라운드 작업을 정해진 시간 실행·비동기 갈래로 남김(2판 고침 1)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 22 (B7): 의존성·import 이름 읽기 (`s2/depnames.py`, 순수) — 정의 파일 `detect` 꼴(R3)

**Files:**
- Create: `lv-stat/service/s2/depnames.py`(표준 `re`·`json`·`fnmatch`만, s2lib를 부르지 않음)
- Test: `lv-stat/service/tests/test_depnames.py`(같은 프로세스)

**Interfaces:**
- Consumes: C1 `detect` 꼴(R3, A1 검사 5). 꼴은 A 하나뿐이다.
  - 접두어: `npm:` `pypi:` `maven:` `pub:` `go:` `java:` `py:` `js:`
  - files: fnmatch glob
  - configs: 소문자 부분 글
  - 끝의 `/`·`*`: 접두어 표시
- Produces:
  - `PREFIXES = ('npm', 'pypi', 'maven', 'pub', 'go', 'java', 'py', 'js')`. 앞 다섯은 의존성 파일의 생태계, 뒤 셋은 소스 import의 생태계다.
  - `dep_eco(path) -> str | None`

    | 파일 | 생태계 |
    |---|---|
    | `package.json` | npm |
    | `requirements*.txt`·`Pipfile`·`pyproject.toml`·`setup.py` | pypi |
    | `pom.xml`·`build.gradle`·`build.gradle.kts` | maven |
    | `pubspec.yaml` | pub |
    | `go.mod` | go |
    | 그 밖(`Cargo.toml`·잠금 파일 등) | None |

  - `import_eco(path) -> str | None`

    | 확장자 | 생태계 |
    |---|---|
    | `.java`·`.kt` | java |
    | `.py`·`.ipynb` | py |
    | `.js`·`.jsx`·`.mjs`·`.cjs`·`.ts`·`.tsx`·`.vue`·`.svelte` | js |
    | 그 밖(`.dart`·`.go` 등) | None. Dart·Go는 `pub:`·`go:` 의존성 파일로만 잰다 |

  - `dep_names(path, text) -> list[tuple[str, int]]`, `import_names(path, text) -> list[tuple[str, int]]`
    - 돌려주는 값은 (이름, 줄 번호 1부터)다. 파일 차례이고, 같은 이름은 첫 줄만 남긴다.
    - 생태계를 모르는 파일은 `[]`다.
    - Python 3.10이라 `tomllib` 없이 줄 정규식으로 읽는다.
  - `parse_entry(entry) -> (eco, body, is_prefix)`
    - 첫 `:` 앞이 PREFIXES에 없으면 ValueError다.
    - 끝이 `/`·`*`면 is_prefix다. 끝 `*`는 뗀다.
  - `match(entry, eco, name) -> bool`
  - `match_file(glob, path) -> bool`: `fnmatch.fnmatchcase(path, glob)`. path는 레포 상대 경로다.
  - `match_config(sub, line) -> bool`: `sub.lower() in line.lower()`

- [ ] **Step 1: 실패하는 시험** — class `DepNamesTest`(각 줄이 `assertEqual`·`assertIs`·`assertTrue`·`assertFalse`·`assertRaises` 하나):
```python
D.dep_eco("web/package.json") == "npm"; D.dep_eco("requirements-dev.txt") == "pypi"; D.dep_eco("svc/pyproject.toml") == "pypi"
D.dep_eco("app/build.gradle.kts") == "maven"; D.dep_eco("pubspec.yaml") == "pub"; D.dep_eco("go.mod") == "go"
D.dep_eco("Cargo.toml") is None; D.dep_eco("package-lock.json") is None
D.import_eco("a.kt") == "java"; D.import_eco("n.ipynb") == "py"; D.import_eco("App.vue") == "js"; D.import_eco("main.dart") is None; D.import_eco("main.go") is None
D.dep_names("web/package.json", '{\n  "name": "web",\n  "dependencies": {\n    "react": "^18.2.0",\n    "@supabase/supabase-js": "2.0.0"\n  },\n  "devDependencies": {\n    "vite": "5.0.0"\n  }\n}\n') == [("react", 4), ("@supabase/supabase-js", 5), ("vite", 8)]
D.dep_names("requirements.txt", "# web\nFastAPI==0.110\nlangchain_openai>=0.1 ; python_version>'3.9'\n-r base.txt\nuvicorn[standard]\ngit+https://x/y.git\n") == [("fastapi", 2), ("langchain-openai", 3), ("uvicorn", 5)]
D.dep_names("pyproject.toml", '[project]\ndependencies = [\n  "Django>=5",\n  "psycopg[binary]",\n]\n[tool.poetry.dependencies]\npython = "^3.11"\nredis = "^5"\n') == [("django", 3), ("psycopg", 4), ("redis", 8)]
D.dep_names("Pipfile", '[packages]\nflask = "*"\n[dev-packages]\npytest = "*"\n') == [("flask", 2), ("pytest", 4)]
D.dep_names("setup.py", "setup(\n    install_requires=[\n        'boto3>=1.0',\n        \"sqlalchemy\",\n    ],\n)\n") == [("boto3", 3), ("sqlalchemy", 4)]
D.dep_names("pom.xml", "<project>\n<parent>\n<groupId>org.springframework.boot</groupId>\n<artifactId>spring-boot-starter-parent</artifactId>\n</parent>\n<dependencies>\n<dependency>\n<groupId>org.mybatis</groupId>\n<artifactId>mybatis</artifactId>\n</dependency>\n</dependencies>\n</project>\n") == [("org.springframework.boot:spring-boot-starter-parent", 4), ("org.mybatis:mybatis", 9)]
D.dep_names("build.gradle.kts", "plugins {\n  id(\"org.springframework.boot\") version \"3.2.0\"\n}\ndependencies {\n  implementation(\"org.springframework.boot:spring-boot-starter-data-jpa\")\n  runtimeOnly(\"com.mysql:mysql-connector-j:8.3.0\")\n}\n") == [("org.springframework.boot:spring-boot-starter-data-jpa", 5), ("com.mysql:mysql-connector-j", 6)]
D.dep_names("build.gradle", "dependencies {\n    implementation 'org.springframework.boot:spring-boot-starter-web'\n    testImplementation platform('org.junit:junit-bom:5.10.0')\n}\n") == [("org.springframework.boot:spring-boot-starter-web", 2), ("org.junit:junit-bom", 3)]
D.dep_names("pubspec.yaml", "name: app\ndependencies:\n  flutter:\n    sdk: flutter\n  http: ^1.2.0\n  supabase_flutter: ^2.0.0\ndev_dependencies:\n  flutter_test:\n    sdk: flutter\n") == [("flutter", 3), ("http", 5), ("supabase_flutter", 6), ("flutter_test", 8)]
D.dep_names("go.mod", "module x\n\ngo 1.22\n\nrequire (\n\tgithub.com/gin-gonic/gin v1.9.1\n\tgolang.org/x/text v0.14.0 // indirect\n)\nrequire github.com/redis/go-redis/v9 v9.5.0\n") == [("github.com/gin-gonic/gin", 6), ("github.com/redis/go-redis/v9", 9)]
D.import_names("a.py", "import os\nfrom fastapi import FastAPI\nimport sqlalchemy.orm as orm, json\nfrom google.cloud import bigquery\nfrom . import util\n") == [("os", 1), ("fastapi", 2), ("fastapi.FastAPI", 2), ("sqlalchemy.orm", 3), ("json", 3), ("google.cloud", 4), ("google.cloud.bigquery", 4)]
D.import_names("n.ipynb", '{\n "cells": [\n  {\n   "cell_type": "code",\n   "source": [\n    "import torch\\n",\n    "from sklearn.model_selection import train_test_split"\n   ]\n  }\n ]\n}\n') == [("torch", 6), ("sklearn.model_selection", 7), ("sklearn.model_selection.train_test_split", 7)]
D.import_names("a.tsx", "import React from 'react';\nconst axios = require(\"axios\");\nimport('./lazy');\nexport { x } from '@tanstack/react-query';\nimport './a.css';\nimport {\n  useState,\n} from 'preact/hooks';\n") == [("react", 1), ("axios", 2), ("@tanstack/react-query", 4), ("preact/hooks", 8)]
D.import_names("A.java", "package a;\nimport org.springframework.web.bind.annotation.GetMapping;\nimport static org.junit.Assert.*;\n") == [("org.springframework.web.bind.annotation.GetMapping", 2), ("org.junit.Assert", 3)]
D.import_names("a.kt", "import io.ktor.server.engine.embeddedServer\nimport org.jetbrains.exposed.sql.Table as T\n") == [("io.ktor.server.engine.embeddedServer", 1), ("org.jetbrains.exposed.sql.Table", 2)]
D.import_names("App.vue", "<template><div/></template>\n<script setup>\nimport { ref } from 'vue'\n</script>\n") == [("vue", 3)]
D.parse_entry("npm:@supabase/") == ("npm", "@supabase/", True); D.parse_entry("js:react-native-*") == ("js", "react-native-", True)
D.parse_entry("maven:org.springframework.boot:*") == ("maven", "org.springframework.boot:", True); D.parse_entry("py:fastapi") == ("py", "fastapi", False)
assertRaises(ValueError): D.parse_entry("cargo:tokio"), D.parse_entry("react")
assertTrue: D.match("npm:react", "npm", "react"), D.match("npm:@supabase/", "npm", "@supabase/supabase-js"), D.match("npm:react-native-*", "npm", "react-native-maps"),
            D.match("pypi:langchain_openai", "pypi", "langchain-openai"), D.match("pypi:psycopg2-binary", "pypi", "Psycopg2_Binary"),
            D.match("maven:org.springframework.boot:*", "maven", "org.springframework.boot:spring-boot-starter-web"),
            D.match("maven:com.mysql:mysql-connector-j", "maven", "com.mysql:mysql-connector-j"), D.match("pub:supabase_flutter", "pub", "supabase_flutter"),
            D.match("go:github.com/gin-gonic/gin", "go", "github.com/gin-gonic/gin"), D.match("py:sqlalchemy", "py", "sqlalchemy.orm"),
            D.match("py:google.cloud.bigquery", "py", "google.cloud.bigquery"),
            D.match("java:org.springframework.boot", "java", "org.springframework.boot.autoconfigure.SpringBootApplication"),
            D.match("js:@tanstack/react-query", "js", "@tanstack/react-query/devtools"), D.match("js:react-native-*", "js", "react-native-maps")
assertFalse: D.match("npm:react", "npm", "react-dom"), D.match("js:react", "js", "react-native"), D.match("npm:react", "js", "react"),
             D.match("py:google.cloud.bigquery", "py", "google.cloud"), D.match("java:org.springframework.boot", "java", "org.springframework.bootstrap.X"),
             D.match("maven:org.springframework.boot:*", "maven", "org.springframework.bootx:a")
assertTrue: D.match_file("Dockerfile", "Dockerfile"), D.match_file("**/Dockerfile", "api/Dockerfile"), D.match_file("*.tf", "infra/main.tf"),
            D.match_file(".github/workflows/*.yml", ".github/workflows/d.yml"), D.match_config("mongodb+srv://", "  uri: MongoDB+SRV://u@h/db")
assertFalse: D.match_file("**/Dockerfile", "Dockerfile"), D.match_file("Dockerfile", "api/Dockerfile"), D.match_config("jdbc:mysql:", "jdbc:postgresql://h/db")
```
- [ ] **Step 2:** `시험(test_depnames.py)` → FAIL `ModuleNotFoundError: No module named 'depnames'`.
- [ ] **Step 3: 구현** — 시그니처·시험대로 쓴다. 시험이 정하지 않는 것은 아래와 같다.
  - `match`
    - 두 쪽을 소문자로 비교한다. pypi는 PEP 503(`[-_.]+` → `-`)으로 맞춘다.
    - 생태계가 다르면 늘 거짓이다.
    - 의존성 생태계: 같으면 참이다. is_prefix면 접두사여도 참이다.
    - import 생태계: 같거나 하위 모듈이면 참이다(java·py는 `body + '.'`, js는 `body + '/'`로 시작). is_prefix면 접두사여도 참이다.
  - pom: `<parent>`·`<dependency>`·`<plugin>` 묶음마다 처음 나온 groupId·artifactId(차례 무관)를 `group:artifact`로 낸다. 줄은 artifactId 줄이다.
  - Gradle
    - 의존성 설정 이름 뒤의 따옴표 `group:artifact[:version]`만 읽는다. 설정 이름은 implementation·api·compileOnly·runtimeOnly·testImplementation·testRuntimeOnly·annotationProcessor·kapt·ksp·developmentOnly·classpath·compile·testCompile이다.
    - `platform(…)` 안도 읽는다. plugins의 id는 읽지 않는다.
  - go.mod: `// indirect` 줄을 뺀다.
  - 노트북: `^\s*"(.*)",?\s*$` 꼴 줄의 글을 JSON 글로 풀어 Python 줄로 읽는다. 줄 번호는 노트북 파일의 줄이다.
- [ ] **Step 4:** → PASS, 3.10 PASS.
- [ ] **Step 5:** `git add lv-stat/service/s2/depnames.py lv-stat/service/tests/test_depnames.py` → `git commit -m "feat(lv-stat): 의존성·import 이름 읽기 부품(정의 파일 detect 꼴)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 23 (B8): 기술 꼬리표 (`s2/techtags.py`, 고침 1) — 모노레포는 빌드 폴더 단위(R20), Review Focus 2(작업자 쪽)

**Files:**
- Create: `lv-stat/service/s2/techtags.py`
  - 맨 위는 순수하다: re·json·os·sys·fnmatch·depnames만 부른다.
  - s2lib·cat_prog_deploy·backend_gate·defs는 `build`·`main` 안에서만 부른다.
- Modify: `lv-stat/service/tests/s2fixture.py`: `MINI_VERSION`, `MINI_DEFS`, `write_mini_defs(folder) -> str`를 더한다.
- Test: `lv-stat/service/tests/test_techtags.py`. 순수 함수와 진짜 정의 읽기는 같은 프로세스에서, CLI는 하위 프로세스에서 시험한다.

**Interfaces:**
- Consumes:
  - B2~B6 칸
    - B2: `pairs_by_repo`·`local_pairs`·`techs_by_repo`
    - B3: `external_keys_by_repo`
    - B4: `stats.mobile.repos`
    - B5: 배포 항목 `providers`
    - B6: WAS4 `branches`
  - 다른 s2 칸
    - cat_db: `database.posting_db.by_repo`
    - cat_de: `dataeng.extras.by_tech[t].repos`·`stats.tech_records.Airflow.repos`
    - cat_backend_a: `backend.gate.by_repo[r].frameworks[fw].pass_`·`s5_targets`
    - cat_backend_b: `backend.extras.EXT2.by_repo`·`backend.api.API7.by_repo`
    - cat_prog_deploy: `prog.commits:<lg>.by_repo`
  - 읽는 부품
    - B7 depnames
    - `cat_prog_deploy.RepoCtx`(`own_lines`·`texts`)
    - `backend_gate.kind_of`·`fw_from_build`
  - A1 `defs.load(path=None) -> Defs`: `.techs`·`.kinds`·`.canonical()`·`.detectable_names()`·`.languages()`·`.dict_version`
- Produces:
  - CLI: `python3 -I -B s2/techtags.py P01 [<techs.json>]`. 정의 경로가 없으면 `defs.load(None)` = `defs/techs.json`이다. 결과는 `out/P01/tags.json`에 쓴다.
```json
{"schema": "lv-stat-tags/1", "dictVersion": "<C1>", "repos": ["<색인한 레포 키>"],
 "units": {"<레포>": ["<단위 키>"]}, "folders": {"<단위 키>": "<빌드 폴더. 레포 하나가 단위면 ''>"},
 "gate": {"passed": ["<레포>"], "pending": ["<게이트 S5 대상 레포>"]},
 "used": {"<C ≠ L>": {"<정규 이름>": ["<단위>"]}}, "languages": {"<Linguist 언어>": ["<단위>"]},
 "kinds": {"<C>": {"<종류>": ["<단위>"]}}, "branches": {"<C>": {"<갈래>": ["<단위>"]}},
 "usedTechs": ["<정규 이름>"], "detectable": {"<C>": ["<정규 이름>"]}, "unmapped": ["<원어 이름>"],
 "evidence": {"<단위>": {"<정규 이름>": [{"path": "…", "line": 1, "how": "dep|import|file|config|derived"}]}}}
```
  - 순수 함수
    - `Units(repo_key, roots)`(`.keys`, `.folders`, `.of(path) -> list[단위]`)
    - `build_roots(files, kind_of=lambda f: f['kind']) -> list[폴더]`
    - `canon(D, raw) -> str | None`: 끝의 `(로컬)`을 떼고 `D.canonical`
    - `index_detect(D) -> Detect`: 접두어를 모르면 ValueError
    - `code_tags(path, text, own, det) -> list[(이름, 줄, how)]`
    - `branch_repos(d) -> {C: {갈래: [레포]}}`
    - `kind_units(used, languages, D) -> {C: {종류: [단위]}}`
    - `static_detectable(D) -> {C: [이름]}`
  - `build(pid, defs_path=None) -> dict`: CLI가 부른다.
  - 상수
    - `BRANCH_KEYS`: 12쌍. B async·batch·realtime·external, F external·mobile, E dataplatform, A llm·ml·finetune_serving·mlops·vision.
    - `BUILD_FILES`: `backend_gate`의 NODE_BUILD·JVM_BUILD·PY_BUILD·OTHER_BUILD 이름. `*.csproj`도 빌드 파일이다.
    - `GATE_FW`(= `backend_gate.FW_NAME`), `DE_TECHS`(= `cat_de.TECHS`)
    - `PLATFORM = ('Databricks', 'Snowflake', 'BigQuery', 'Iceberg', 'Hadoop')`, `LLM_KINDS = ('chat', 'embedding', 'rerank', 'moderation', 'fine-tuning')`
    - `LANG_DETECTABLE`
    - `O_EVIDENCE_NATIVE`: B5 `PROVIDERS`·`RULE_PROVIDERS`의 이름 모두 + `'GitHub Actions'`·`'Docker'`. 정렬한 literal로 둔다. `Firebase Hosting`은 들고 `Firebase`는 없다(R30).
    - `REQUIRED_NATIVE = O_EVIDENCE_NATIVE + GATE_FW 값 + ('MySQL', 'PostgreSQL', 'MariaDB', 'Oracle', 'SQL Server', 'SQLite', 'MongoDB', 'Cassandra', 'Elasticsearch', 'Redis', 'DynamoDB') + DE_TECHS + ('Airflow', 'OpenAI', 'Anthropic')`
    - `MAX_READ = 600_000`, `EVIDENCE_MAX = 5`
  - `s2fixture.MINI_DEFS`: A 꼴 합성 정의(R4). `MINI_VERSION = "2000-01-01.1"`(합성 판).
    - 기술 칸은 정확히 `name aliases kind categories detect detectable qsh noScan caseSensitive`이다(qsh 거짓, noScan []).
    - techs

      | 이름 | 종류 | 카테고리 | detect·그 밖 |
      |---|---|---|---|
      | React | frontend_framework | F | deps `npm:react`, imports `js:react` |
      | Next.js | frontend_framework | F | deps `npm:next`, imports `js:next` |
      | React Native | mobile_framework | F | deps `npm:react-native`·`npm:react-native-*`, imports `js:react-native`·`js:react-native-*` |
      | Express | backend_framework | B | `npm:express`·`js:express` |
      | FastAPI | backend_framework | B | `pypi:fastapi`·`py:fastapi` |
      | Spring Boot | backend_framework | B | `maven:org.springframework.boot:*`·`java:org.springframework.boot` |
      | MongoDB | nosql | D | 별칭 mongo. deps `npm:mongoose`·`pypi:pymongo`, configs `mongodb://`·`mongodb+srv://` |
      | MySQL | rdbms | D | configs `jdbc:mysql:` |
      | PostgreSQL | rdbms | D | deps `npm:pg` |
      | Aurora | rdbms | D | detectable 거짓 |
      | Supabase | baas | D, F | `npm:@supabase/`·`js:@supabase/` |
      | AWS | cloud | O | configs `aws-actions/` |
      | S3 | cloud | O, B | deps `npm:@aws-sdk/client-s3`, imports `js:@aws-sdk/client-s3`·`py:boto3` |
      | Vercel | serverless | O | files `vercel.json` |
      | Docker | container | O | files `Dockerfile`·`**/Dockerfile` |
      | GitHub Actions | ci | O | files `.github/workflows/*.yml`·`.github/workflows/*.yaml` |
      | OpenAI | llm_api | A | 별칭 OpenAI API. `pypi:openai`·`npm:openai`·`py:openai`·`js:openai` |
      | Cursor | ai_tool | A | detectable 거짓, caseSensitive Cursor |
      | Figma | other | [] | detectable 거짓 |
      | 언어 Java·JavaScript·Kotlin·Python·Swift·TypeScript | language | L | detect 비움 |

      ECS는 일부러 없다(unmapped 시험).
    - kinds(categories, members는 그 종류 기술 이름의 정렬)
      - language[L]
      - frontend_framework[F](말 `프론트엔드 프레임워크`), mobile_framework[F]
      - backend_framework[B](말 `백엔드 프레임워크`)
      - nosql[D], rdbms[D](말 `RDBMS`), baas[D, F]
      - cloud[O](말 `클라우드`), serverless[O], container[O], ci[O]
      - llm_api[A], ai_tool[A](말 `AI 코딩 도구`)
      - other[]
    - branches: A1 `minimal()`과 같은 12줄(evidence "합성")
    - 그 밖: capabilities `[]`, exclusions `{qsh_words: [], none_words: [], conflict_words: []}`, `source: {}`, `dictVersion: MINI_VERSION`
- [ ] **Step 1: 실패하는 시험**
  - class `TechTagsPureTest`: 같은 프로세스에서 돈다. `sys.path`에 s2 폴더와 서비스 폴더를 둔다. `D = defs.load(write_mini_defs(self.tmp))`.
```python
def test_mini_defs_pass_a_validate(self):              # R4: 합성 정의도 A 꼴
    self.assertEqual(defs.validate(MINI_DEFS), []); self.assertEqual(D.canonical("OpenAI API"), "OpenAI")
def test_canon(self):
    self.assertEqual([T.canon(D, x) for x in ("openai", "Mongo", "OpenAI(로컬)", "ECS")], ["OpenAI", "MongoDB", "OpenAI", None])
def test_units(self):
    u = T.Units("01-mono", ["api", "web"])
    self.assertEqual(u.keys, ["01-mono/api", "01-mono/web"]); self.assertEqual(u.of("api/src/a.js"), ["01-mono/api"])
    self.assertEqual(u.of(".github/workflows/d.yml"), ["01-mono/api", "01-mono/web"])       # 어느 빌드 폴더에도 없음 = 공유
    self.assertEqual(T.Units("01-one", [""]).keys, ["01-one"]); self.assertEqual(T.Units("01-one", ["server"]).of("README.md"), ["01-one"])
    self.assertEqual(T.Units("01-x", []).keys, ["01-x"])
    w = T.Units("01-ws", ["", "packages/a"]); self.assertEqual(w.keys, ["01-ws", "01-ws/packages/a"])
    self.assertEqual((w.of("packages/a/x.js"), w.of("src/y.js")), (["01-ws/packages/a"], ["01-ws"]))
    self.assertEqual(T.build_roots([{"path": "api/pom.xml", "kind": "config"}, {"path": "web/package.json", "kind": "config"},
                                    {"path": "web/node_modules/x/package.json", "kind": "vendor"}, {"path": "api/src/A.java", "kind": "code"}]), ["api", "web"])
def test_code_tags_my_lines_only(self):
    det = T.index_detect(D)
    PKG = '{\n  "dependencies": {\n    "express": "4.0.0",\n    "mongoose": "8.0.0"\n  }\n}\n'
    self.assertEqual(T.code_tags("api/package.json", PKG, {3}, det), [("Express", 3, "dep")])          # 4줄(mongoose)은 남의 줄
    self.assertEqual(T.code_tags("app/application.yml", "spring:\n  data:\n    mongodb:\n      uri: MONGODB+SRV://x\n", {4}, det), [("MongoDB", 4, "config")])
    self.assertEqual(T.code_tags("api/Dockerfile", "FROM x\nRUN y\n", {2}, det), [("Docker", 2, "file")])
    NB = '{\n "cells": [\n  {\n   "cell_type": "code",\n   "source": [\n    "import openai\\n",\n    "x = 1"\n   ]\n  }\n ]\n}\n'
    self.assertEqual(T.code_tags("n.ipynb", NB, {6}, det), [("OpenAI", 6, "import")])
    self.assertEqual(T.code_tags("a.py", "from fastapi import FastAPI\n", set(), det), [])
def test_branch_repos(self):
    d = {"backend_a": {"variables": {"backend.was.WAS4": {"by_repo": {"r1": {"score": 1}, "r2": {"score": 1}, "r3": {"score": 0}},
                                                         "detail_by_repo": {"r1": {"branches": ["schedule"]}, "r2": {"branches": ["async"]}, "r3": {"jobs": 1}}}}},
         "backend_b": {"variables": {"backend.extras.EXT2": {"by_repo": {"r1": 0, "r2": 2}}, "backend.api.API7": {"by_repo": {"r1": "1/2", "r3": "0/0"}}}},
         "fe": {"variables": {"api_calls": {"external_keys_by_repo": {"r4": ["ab12cd34"]}}}, "stats": {"mobile": {"repos": ["r5"]}}},
         "de": {"variables": {"dataeng.extras": {"by_tech": {"Snowflake": {"repos": ["r6"]}, "Kafka": {"repos": ["r7"]}}}}},
         "ai": {"variables": {"ai.integrations": {"pairs_by_repo": {"r8": ["OpenAI/chat"], "r9": ["YOLO(로컬)/vision"]}, "parts": {"local_pairs": ["YOLO(로컬)/vision"]}},
                              "ai.techniques": {"techs_by_repo": {"r10": ["model_training"], "r11": ["fine_tuning"], "r12": ["data_versioning"]}}}}}
    self.assertEqual(T.branch_repos(d), {
        "B": {"async": ["r2"], "batch": ["r1"], "realtime": ["r2"], "external": ["r1"]},
        "F": {"external": ["r4"], "mobile": ["r5"]}, "E": {"dataplatform": ["r6"]},
        "A": {"llm": ["r11", "r8"], "ml": ["r10", "r12", "r9"], "finetune_serving": ["r11"], "mlops": ["r12"], "vision": ["r9"]}})
def test_kind_units_union_and_language_members(self):
    k = T.kind_units({"D": {"MySQL": ["r1"], "PostgreSQL": ["r2"]}}, {"Java": ["r1", "r3"]}, D)
    self.assertEqual((k["D"]["rdbms"], k["L"]["language"], k["F"]["baas"], k["E"]), (["r1", "r2"], ["r1", "r3"], [], {}))
    self.assertNotIn("ai_tool", k["A"])
def test_static_detectable(self):   # Review Focus 2(작업자 쪽): 잴 수 없는 이름은 detectable에 없다
    det = T.static_detectable(D)
    self.assertIn("React", det["F"]); self.assertNotIn("Cursor", det["A"]); self.assertNotIn("Aurora", det["D"])
    self.assertFalse(any("Figma" in v for v in det.values()))
    self.assertIn("Kotlin", det["B"]); self.assertNotIn("Swift", det["B"]); self.assertIn("Swift", det["F"])
    self.assertLessEqual({"Java", "JavaScript", "Kotlin", "Python", "Swift", "TypeScript"}, set(det["O"]))
    self.assertLessEqual({"AWS", "S3", "Vercel", "Docker", "GitHub Actions"}, set(det["O"])); self.assertIn("S3", det["B"])
def test_real_defs_resolve_native_names(self):          # 진짜 defs.load()(A3·A4): R17·R30·R38
    R = defs.load()
    self.assertEqual([n for n in T.REQUIRED_NATIVE if T.canon(R, n) is None], [])
    self.assertEqual([n for n in T.O_EVIDENCE_NATIVE if "O" not in R.techs[T.canon(R, n)]["categories"]], [])
    self.assertIn("Firebase Hosting", T.O_EVIDENCE_NATIVE); self.assertNotIn("Firebase", T.O_EVIDENCE_NATIVE)       # R30: 배포 근거의 이름은 Hosting
    self.assertEqual((set(R.techs["Firebase"]["categories"]), R.techs["Firebase Hosting"]["categories"]), ({"D", "F"}, ["O"]))
```
  - class `TechTagsRepoTest`: 하위 프로세스로 돈다. `run_rules` 뒤에 `run_s2(home, "techtags.py", <정의 경로>)`를 부른다. run_s2가 pid를 앞에 붙이므로 인자는 정의 경로 하나이고, 비우면 진짜 정의를 읽는다.
```python
WF = "name: deploy\non: push\njobs:\n  deploy:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: aws-actions/amazon-ecs-deploy-task-definition@v1\n        with:\n          cluster: c\n"
API = [(OTHER, "api deps", {"requirements.txt": "fastapi\nboto3\n"}, "2026-01-02"),
       (OWN, "api code", {"main.py": "from fastapi import FastAPI\nimport boto3\napp = FastAPI()\n", "Dockerfile": "FROM python:3.12\n",
                          ".github/workflows/deploy.yml": WF}, "2026-01-03")]
SDK = [(OWN, "sdk code", {"s3.py": "import boto3\nc = boto3.client('s3')\n", "vercel.json": '{"version": 2}\n'}, "2026-01-04")]
OPS = [(OTHER, "ops docker", {"Dockerfile": "FROM nginx\n"}, "2026-01-05"), (OWN, "ops note", {"note.py": "N = 1\n"}, "2026-01-06")]

def test_my_lines_only_and_o_from_deploy_evidence(self):
    home = build_person(self.tmp, [("web", react_web()), ("api", API), ("sdk", SDK), ("ops", OPS)]); run_rules(home)
    run_s2(home, "techtags.py", write_mini_defs(self.tmp)); t = out_json(home, "tags.json")
    self.assertEqual(t["used"]["F"], {"React": ["01-web"], "Next.js": ["01-web"]})
    self.assertEqual(t["used"]["B"]["FastAPI"], ["02-api"])              # 의존성 줄은 남의 것, import 줄이 내 것
    self.assertEqual(t["used"]["B"]["S3"], ["02-api", "03-sdk"])          # import boto3: S3의 B 쪽
    self.assertEqual(t["used"]["O"]["Docker"], ["02-api"])                # 04-ops의 Dockerfile은 남의 것
    self.assertEqual(t["used"]["O"]["AWS"], ["02-api"])                   # 배포 근거로만(03-sdk의 boto3는 아님)
    self.assertNotIn("S3", t["used"]["O"])                                 # S3로 내보낸 근거 없음
    self.assertEqual(t["used"]["O"]["Vercel"], ["03-sdk"])
    self.assertEqual(t["used"]["O"]["GitHub Actions"], ["02-api"])
    self.assertIn("ECS", t["unmapped"])
    self.assertEqual(t["languages"]["JavaScript"], ["01-web"])
    self.assertEqual(t["kinds"]["F"]["frontend_framework"], ["01-web"])
    self.assertEqual(t["units"], {k: [k] for k in t["repos"]})            # 빌드 폴더가 둘 이상인 레포 없음
    self.assertLessEqual({"React", "FastAPI", "Docker", "AWS", "S3"}, set(t["usedTechs"]))
    self.assertEqual(t["dictVersion"], MINI_VERSION)
def test_monorepo_tags_by_build_folder(self):           # R20
    MONO = express_api(prefix="mono api", folder="api") + react_web(prefix="mono web", folder="web")
    home = build_person(self.tmp, [("mono", MONO)]); run_rules(home); run_s2(home, "techtags.py", write_mini_defs(self.tmp)); t = out_json(home, "tags.json")
    self.assertEqual(t["units"], {"01-mono": ["01-mono/api", "01-mono/web"]})
    self.assertEqual(t["folders"], {"01-mono/api": "api", "01-mono/web": "web"})
    self.assertEqual(t["used"]["B"]["Express"], ["01-mono/api"])          # import·의존성, 게이트(빌드 파일이 express인 단위)
    self.assertEqual(t["used"]["F"]["React"], ["01-mono/web"])
    self.assertEqual(t["languages"]["JavaScript"], ["01-mono/api", "01-mono/web"])
    self.assertEqual({e["path"] for e in t["evidence"]["01-mono/api"]["Express"] if e["how"] == "dep"}, {"api/package.json"})
def test_real_defs_tags_detect_strings(self):           # R3: 진짜 defs.load()의 detect 글을 그대로 읽는다
    MIX = [(OWN, "mix init", {"Dockerfile": "FROM node:20\n", ".github/workflows/d.yml": WF,
            "package.json": '{\n  "dependencies": {\n    "react-native-maps": "1.0.0",\n    "@supabase/supabase-js": "2.0.0"\n  }\n}\n',
            "pom.xml": "<project>\n<dependencies>\n<dependency>\n<groupId>org.springframework.boot</groupId>\n<artifactId>spring-boot-starter-web</artifactId>\n</dependency>\n</dependencies>\n</project>\n",
            "src/main/resources/application.yml": "spring:\n  data:\n    mongodb:\n      uri: mongodb+srv://user@cluster0.example.net/app\n"}, "2026-01-07")]
    home = build_person(self.tmp, [("mix", MIX)]); run_rules(home); run_s2(home, "techtags.py"); t = out_json(home, "tags.json")
    self.assertEqual(t["dictVersion"], defs.load().dict_version)
    self.assertEqual(t["used"]["F"]["React Native"], ["01-mix"])          # npm:react-native-*
    self.assertEqual((t["used"]["F"]["Supabase"], t["used"]["D"]["Supabase"]), (["01-mix"], ["01-mix"]))   # npm:@supabase/
    self.assertEqual(t["used"]["B"]["Spring Boot"], ["01-mix"])           # maven:org.springframework.boot:*
    self.assertEqual(t["used"]["D"]["MongoDB"], ["01-mix"])               # configs mongodb+srv://
    self.assertIn("config", {e["how"] for e in t["evidence"]["01-mix"]["MongoDB"]})
    self.assertLessEqual({"Docker", "GitHub Actions", "AWS", "ECS"}, set(t["used"]["O"]))   # glob 'Dockerfile'·'**/Dockerfile'로 죽지 않음
def test_o_evidence_names_cover_deploy_tables(self):    # 하위 프로세스: cat_prog_deploy 두 표의 이름 ∪ {'GitHub Actions','Docker'} == O_EVIDENCE_NATIVE
def test_constants_match_s2(self):                      # 하위 프로세스: GATE_FW == backend_gate.FW_NAME,
                                                        # BUILD_FILES == NODE_BUILD + JVM_BUILD + PY_BUILD + tuple(OTHER_BUILD), DE_TECHS == tuple(cat_de.TECHS)
```
- [ ] **Step 2:** `시험(test_techtags.py)` → FAIL `ModuleNotFoundError: No module named 'techtags'`.
- [ ] **Step 3: 구현** — 시그니처·시험이 정하지 않는 규칙:
  - 정의 읽기: `build`가 서비스 폴더를 `sys.path` 끝에 더하고 `import defs`, `defs.load(defs_path)`(None이면 `defs/techs.json`).
  - 단위(R20, 읽는 법은 R35)
    - `build_roots`: 빌드 파일(BUILD_FILES, `*.csproj`)이 있는 폴더를 정렬해 낸다. `backend_gate.kind_of`가 vendor·generated로 보는 파일은 뺀다.
    - 폴더가 2개 이상이면 폴더마다 단위다. 키는 `'<레포>/<폴더>'`이고, 폴더가 `''`면 `'<레포>'`다.
    - 폴더가 1개 이하면 레포 하나가 단위다. 키는 `'<레포>'`이고 folders 값은 `''`다.
    - `Units.of(경로)`는 그 경로를 품는 가장 긴 폴더의 단위다. 어느 폴더에도 없으면(루트에 빌드 파일이 없을 때의 `.github/` 등) 레포의 모든 단위다.
    - 단위는 꼬리표의 단위다. 값을 폴더마다 따로 세는 것은 B뿐이다(B11 가상 사람). L·O·E·D·F·A는 B9가 단위를 레포로 바꿔 센다(R35).
  - code_tags(내 줄만)
    - 레포마다 `cx = cat_prog_deploy.RepoCtx(repo)`를 만든다.
    - 내 줄 = `cx.own_lines(경로)`
      - 색인이 blame하지 않은 파일(kind data인 `pubspec.yaml` 등)은 내 커밋이 건드렸으면 다시 blame한다.
      - None이거나 빈 집합이면 그 파일은 건너뛴다.
    - 글 = `cx.texts(경로들)`
    - 읽는 파일: `kind_of`가 vendor·generated·doc·test가 아니고 MAX_READ 이하이며, 아래 넷 중 하나인 파일.
      - `dep_eco`가 있다.
      - `import_eco`가 있고 kind가 code·notebook이다.
      - kind가 code·config·notebook이다(configs를 찾는다).
      - `detect.files`에 맞는다.
    - 근거 넷
      - dep: 의존성 이름의 줄이 내 줄
      - import: import 줄이 내 줄
      - config: 내 줄에서 `match_config`. dep 파일·code·config·notebook만 본다.
      - file: `match_file`이 맞으면 그 파일의 첫 내 줄
    - (이름, 줄, how)마다 한 번, 줄 차례로 낸다. evidence는 (단위, 이름)마다 EVIDENCE_MAX개까지다.
  - used[C]
    - 근거가 있는 기술의 categories 중 C에 넣는다. 단위 = 근거 파일의 `Units.of`.
    - L은 넣지 않는다(languages가 맡음).
    - O는 넣지 않는다. O는 배포 근거로만 잰다(부록 A 23번).
    - kind `ai_tool`(줄 규칙 7)·`language`인 기술은 넣지 않는다.
  - derived
    - 원어 이름 → `canon` → 정규 이름이다. 그 C가 categories에 있을 때만 넣는다. 못 풀면 `unmapped`에 남긴다.
    - O
      - 배포 항목(`stats.repos[r].items`) 중 cls `deploy`·example 아님·`mine[0]` 참(제안 A로 센 근거)인 항목의 `providers`를 넣는다.
      - 그 항목이 `.github/workflows/`에 있으면 `'GitHub Actions'`도 넣는다.
      - cls `trace-docker` 항목은 그 경로에 내 줄이 있을 때 `'Docker'`를 넣는다.
      - 단위 = 항목 경로의 `Units.of`. O의 Firebase 이름은 `Firebase Hosting`이고 `paas.firebase`·`firebase deploy` 근거로만 생긴다(R30). `Firebase`(F·D)는 code_tags(SDK 의존성·import)로만 붙는다.
    - B: `backend.gate.by_repo[r].frameworks[fw].pass_`가 참이면 `GATE_FW[fw]`. 단위 = 빌드 파일이 fw를 가리키는 단위(`backend_gate.fw_from_build`)이고, 그런 단위가 없으면 레포의 모든 단위다.
    - D: `database.posting_db.by_repo[r]`. `'(미상)'`이 든 이름은 버린다.
    - E: `dataeng.extras.by_tech[t].repos`(t ∈ DE_TECHS). `stats.tech_records.Airflow.repos`는 `'Airflow'`다.
    - A: `ai.integrations.pairs_by_repo[r]`의 `'/'` 앞(제공자).
    - D·E·A의 단위 = 레포의 모든 단위다(그 값은 레포로 센다, R20·R35).
  - branches(BRANCH_KEYS, 단위 = 레포의 모든 단위)

    | 갈래 | 근거가 있는 레포 |
    |---|---|
    | B async·batch | WAS4 `by_repo[r].score == 1`이고 `detail_by_repo[r].branches`에 `'async'`·`'schedule'` |
    | B realtime | `backend.extras.EXT2.by_repo[r] > 0` |
    | B external | `backend.api.API7.by_repo[r]` `'n/d'`의 d > 0 |
    | F external | `api_calls.external_keys_by_repo` |
    | F mobile | `stats.mobile.repos` |
    | E dataplatform | `by_tech[t].repos`, t ∈ PLATFORM |
    | A llm | `techs_by_repo` ∩ TECH_LLM, 또는 pairs 종류 ∈ LLM_KINDS |
    | A ml | `techs_by_repo` ∩ TECH_ML, 또는 local_pairs에 든 쌍 |
    | A finetune_serving | techs ∩ {fine_tuning, serving} |
    | A mlops | techs ∩ {model_save, serving, data_versioning} |
    | A vision | pairs 종류 `'vision'` |

  - languages[lg]
    - `prog.commits:<lg>.by_repo` 값 > 0인 레포의 단위다.
    - 단위가 여럿이면 그 언어 파일이 있는 단위만이다. 색인 파일 중 `prog_lang == lg`이고 `my_lines > 0`인 파일을 본다. 하나도 없으면 모든 단위다.
  - kinds[C][k] = ∪ used[C][m]. m ∈ k.members, C ∈ k.categories, k ≠ ai_tool이다. language 종류는 languages[m]의 합집합이다.
  - usedTechs = used의 모든 이름 ∪ languages
  - gate.passed는 게이트 통과 레포다. gate.pending은 final-backend_a `s5_targets` 중 var `backend.gate`인 대상의 레포다.
  - static_detectable[C]
    - L = `D.languages()`
    - O = canon(O_EVIDENCE_NATIVE) 중 categories에 `'O'`가 있는 기술 ∪ `D.languages()`. 작업자는 O를 배포 근거로만 잰다.
    - 그 밖 C = `D.detectable_names(C)` 중 language가 아닌 이름 ∪ (`D.languages()` ∩ LANG_DETECTABLE[C])
```python
LANG_DETECTABLE = {'B': ['Java', 'Kotlin', 'JavaScript', 'TypeScript', 'Python'],                          # backend_gate.FW_LANG
                   'F': ['JavaScript', 'TypeScript', 'Dart', 'Kotlin', 'Swift', 'Java'],                   # cat_fe COMP·SCRIPT·MOBILE_EXT
                   'A': ['Python', 'JavaScript', 'TypeScript', 'Java', 'Kotlin', 'Dart'],                  # cat_ai PY·JS·JVM·DART_EXT
                   'D': ['Java', 'Kotlin', 'Python', 'JavaScript', 'TypeScript', 'SQL', 'PHP', 'Go', 'C#', 'Dart', 'Ruby', 'C'],  # cat_db REL_STACKS
                   'E': ['Python', 'SQL', 'Java', 'Scala', 'Kotlin', 'JavaScript', 'TypeScript', 'Shell']}  # cat_de LINE_EXT
```
- [ ] **Step 4:** → PASS(13개), 3.10 PASS, 전체 PASS.
- [ ] **Step 5:** `git add lv-stat/service/s2/techtags.py lv-stat/service/tests/s2fixture.py lv-stat/service/tests/test_techtags.py` → `git commit -m "feat(lv-stat): 레포·빌드 폴더마다 내 줄로 쓴 기술 꼬리표(2판 고침 1)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 24 (B9): 부분집합 다시 계산 · 변수 값 · AI 도구 값 (`s2/subset.py`)

**Files:**
- Create: `lv-stat/service/s2/subset.py`
- Test: `lv-stat/service/tests/test_subset.py`. 합성 final-*.json을 `LV_S2_HOME/out/<pid>/`에 써서 하위 프로세스로 탐침한다(test_calc 방식). 진짜 규칙 결과로 하는 시험도 한 개 있다.

**Interfaces:**
- Consumes:
  - `calc`: `stage`, `r1`, `mean_known`, `FIXED`, `SPEC`, `NAMES`, `PROG`, `variables`, `value`, `num`, `category`, `backend`, `load`
  - `cat_ai_rules.TECH_LLM`·`TECH_ML`, `s2lib.duration_days`·`kst_date`
  - B1~B4 칸
- Produces:
  - `recompute(code: str, d: dict, units) -> {"lv": float | None, "unknown": int, "repos": int}`
    - code ∈ `L O E D F A`, `d = calc.load(pid)`.
    - `units`는 레포 키나 단위 키(`<레포>/<폴더>`, B8)다.
    - L·O·E·D·F·A는 단위를 레포로 바꿔(`u.split('/', 1)[0]`, 같은 레포는 한 번) 그 레포의 재료만 쓴다. s2 재료가 레포 단위이고, 폴더별 재료를 만들면 설계 3장의 5가지 고침을 넘기 때문이다(R20 읽는 법, R35).
    - `repos`는 레포 수다. 전체 레포면 `calc.calc_person`과 같다.
  - `depth_of(d, units) -> tuple[int | None, bool]`
  - `backend_of(d_virtual: dict, d: dict, units) -> {"lv", "unknown", "repos"}`
    - lv·unknown = `calc.backend(d_virtual, depth_of(d, units), recompute('O', d, units))`
    - `repos`는 단위 수다.
    - 알려진 섞임(R35): `depth_of`·`recompute('O')`도 단위를 레포로 바꾼다. 그래서 같은 레포 안 두 백엔드 단위는 B 값에 같은 D 깊이·O를 쓴다. 게이트·로그인·WAS·API·로그는 d_virtual(폴더로 거른 가상 사람, B11)의 값이다.
  - `variables(d) -> {C: {변수 id: {"value": number | None, "stage": 0..5 | None, "unknown": bool}}}`

    | C | 변수 |
    |---|---|
    | L | `prog.commits|lines|period:<언어>` |
    | O | `deploy.repos`·`deploy.period` |
    | B | `backend.gate`·`backend.login`·`backend.was`·`backend.api`·`backend.log`(stage None) |
    | E | `dataeng.dags`·`dataeng.period` |
    | D | `database.depth`(stage = 값)·`database.tables`·`database.period` |
    | F | `api_calls`·`data_io`·`events` |
    | A | `ai.integrations`·`ai.techniques`(stage = max(LLM, ML))·`ai.features` |

    unknown은 calc와 같다: 단계가 없거나 대기이면 참이다.
  - `PR_STAGES = [1, 2, 5, 12, 30]`, `ai_tool(d) -> {"prStage": int, "trace": bool}`
    - prStage = `calc.stage(ai.verified_prs 값, PR_STAGES)`. 값이 없으면 0이다.
    - trace = `ai.tool_trace` 값이 `True`인지.
  - CLI `python3 -I -B s2/subset.py P01 <요청.json> <결과.json>`
    - 요청: `{"entries": [{"id": [field, C, key], "c": C, "units": [...]}], "backend": [{"id": [...], "vpid": "P0k", "units": [...]}]}`
    - 결과: `{"results": [{"id": [...], "entry": {lv, unknown, repos}}]}`
- [ ] **Step 1: 실패하는 시험** — class `SubsetTest`. PROBE가 `recompute`·`backend_of`·`variables`·`ai_tool`을 불러 JSON으로 찍는다.
```python
def test_L_uses_union_of_repo_dates(self):
    # Python 커밋 by_repo {r1: 20, r2: 10}, 줄 {r1: 900, r2: 300}, 날짜 r1 2026-01-01~01-10(10일), r2 2026-03-01
    self.assertEqual(sub("L", ["r1"]), {"lv": 2.0, "unknown": 0, "repos": 1})        # 20→2, 900→2, 10일→2
    self.assertEqual(sub("L", ["r2"]), {"lv": 1.7, "unknown": 0, "repos": 1})        # 10→2, 300→2, 1일→1
    self.assertEqual(sub("L", ["r1", "r2"]), {"lv": 2.7, "unknown": 0, "repos": 2})  # 30→3, 1200→3, 11일→2
def test_O_repo_count_and_period_mean(self):
    # deploy.repos by_repo {r1: 1, r2: 1, r3: 0}, deploy.period by_repo {r1: 40, r2: 100}
    self.assertEqual(sub("O", ["r1"])["lv"], 1.5); self.assertEqual(sub("O", ["r1", "r2"])["lv"], 2.5); self.assertEqual(sub("O", ["r3"])["lv"], 0.0)
def test_D_depth_max_tables_sum(self):
    # depth by_repo {r1: 4, r2: 1}, tables {r1: 8, r2: 2}, dates r1 30일, r2 1일
    self.assertEqual(sub("D", ["r1"])["lv"], 3.3); self.assertEqual(sub("D", ["r2"])["lv"], 1.0)   # (4+3+3)/3, (1+1+1)/3
def test_F_union_of_keys_and_mobile_only_unknown(self):
    # keys_by_repo {r1: [a, b], r2: [b]}, mobile_keys_by_repo {r3: [c]}, data_io.keys_by_repo {r1: [a]}, events by_repo {r1: 10, r3: 1}
    self.assertEqual(sub("F", ["r1", "r2"]), {"lv": 1.3, "unknown": 0, "repos": 2})   # API 2→1, 송수신 1→1, 이벤트 10→2, 4/3
    self.assertEqual(sub("F", ["r3"]), {"lv": 1.0, "unknown": 1, "repos": 1})         # 모바일만: 송수신 모름
def test_A_union_and_llm_ml_max(self):
    # pairs_by_repo {r1: [OpenAI/chat], r2: [OpenAI/chat, OpenAI/embedding]}, techs_by_repo {r1: [rag], r2: [model_training, data_split]}, features_by_repo {r2: [f1]}
    self.assertEqual(sub("A", ["r1"])["lv"], 0.7)        # 연동 1→1, 기법 LLM 1→1, 기능 0→0
    self.assertEqual(sub("A", ["r1", "r2"])["lv"], 1.7)  # 연동 2→2, 기법 max(LLM 1→1, ML 2→2)=2, 기능 1→1
def test_pending_target_in_subset_is_unknown(self):
    # database.depth 값 None, by_repo {r1: 0, r2: 0}, s5_targets [{"var": "database.depth", "repo": "r2"}]
    self.assertEqual(sub("D", ["r1"])["unknown"], 0); self.assertEqual(sub("D", ["r2"])["unknown"], 1)
def test_units_map_to_their_repo(self):               # R20·R35: 폴더 단위는 그 레포의 재료로 센다
    self.assertEqual(sub("D", ["r1/api", "r1/web"]), {"lv": 3.3, "unknown": 0, "repos": 1})
    self.assertEqual(backend("P02", ["r1/api", "r1/web"]), {"lv": 2.7, "unknown": 0, "repos": 2})   # B의 repos는 단위 수
    self.assertEqual(backend("P02", ["r1/api"]), {"lv": 2.7, "unknown": 0, "repos": 1})             # 알려진 섞임: 폴더 하나도 r1의 D 깊이 4·O 2.0을 쓴다
def test_full_set_matches_calc_person(self):          # 위 합성 파일 전부, 모든 C에 대해 recompute(c, d, 모든 레포)의 lv·unknown == calc_person[c]
def test_full_set_matches_calc_on_real_rules(self):   # s2fixture: [("api", 「B1의 API」), ("web", react_web()), ("app", rn_app())] → run_rules → 같은 비교
def test_backend_of_uses_subset_depth_and_deploy(self):
    # P02 final: 게이트 1, login 3.0, was 2.0, api 4.0, log 1.0 / P01 final: depth by_repo {r1: 4, r2: 1}, deploy.repos {r1: 1, r2: 0}, period {r1: 50}
    self.assertEqual(backend("P02", ["r1"]), {"lv": 2.7, "unknown": 0, "repos": 1})   # (3+2+4+1+4+2.0)/6, O = (1+3)/2
    self.assertEqual(backend("P02", ["r2"]), {"lv": 1.8, "unknown": 0, "repos": 1})   # (3+2+4+1+1+0.0)/6
def test_variables_and_ai_tool(self):
    # verified_prs 5, tool_trace True → {"prStage": 3, "trace": True}; verified_prs 0, tool_trace None → {"prStage": 0, "trace": False}
    # variables D: database.depth == {"value": 4, "stage": 4, "unknown": False}; 대기 0인 F data_io → {"value": None, "stage": None, "unknown": True}
def test_cli_writes_results(self):   # 요청 파일 → 결과 파일의 id 차례·entry 모양
```
- [ ] **Step 2:** `시험(test_subset.py)` → FAIL(탐침 rc 1, stderr `ModuleNotFoundError: No module named 'subset'`).
- [ ] **Step 3: 구현** — 대기 판단과 카테고리 값을 쓴다(calc.read·calc.staged를 부분집합으로 옮긴 것).
```python
TARGET_VAR = {'ai.integrations': 'integrations', 'ai.techniques': 'techniques', 'ai.features': 'features'}
def repos_of(units):           # 레포 키에는 '/'가 없다(analyze의 레포 키 규칙 '[A-Za-z0-9._-]')
    return sorted({u.split('/', 1)[0] for u in units})
def held(d, key, vid, S):      # 그 변수의 LLM 대상(마무리 파일에 남은 has_trace 대상) 중 레포가 S에 있는 것
    return any(t.get('var') == TARGET_VAR.get(vid, vid) and t.get('repo') in S for t in (d.get(key) or {}).get('s5_targets') or [])
def staged(d, key, vid, v, S, starts):   # 기록이 없으면 v는 None. calc.read와 같이 대기인 0은 None
    h = held(d, key, vid, S); v = None if h and not v else v; s = calc.stage(v, starts); return s, s is None or h
```
  재료(S = `repos_of(units)`):
  - L: 언어마다 커밋 Σby_repo, 줄 Σby_repo, 기간 `duration_days(∪dates_by_repo)` → 단계 평균, 가장 높은 언어. S에 언어가 없으면 `'prog'`가 있을 때 0.0이다.
  - O: 레포 Σ`deploy.repos.by_repo`, 기간 `round(mean(deploy.period.by_repo[k], k ∈ S), 1)`(없으면 0) → `calc.category('O', …)`
  - E: DAG Σby_repo, 기간 ∪dates
  - D: 깊이 max(by_repo, 없으면 0)(값이 곧 단계, 대기면 None), 테이블 Σ, 기간 ∪dates
  - F: API `|∪keys_by_repo ∪ ∪mobile_keys_by_repo|`, 송수신 `|∪data_io.keys_by_repo|`(S의 웹 키가 0이고 모바일 키가 1개 이상이면 None), 이벤트 Σby_repo
  - A: 연동 `|∪pairs|`. 기법은 llm = `|∪techs ∩ TECH_LLM|`, ml = `|∪techs ∩ TECH_ML|`이고, 값은 llm+ml, 단계는 max다. 기능 `|∪features|`.
  - 결과의 `"repos"`는 L·O·E·D·F·A가 `len(S)`, backend_of가 `len(units)`다.
  - 같은 프로젝트 사본은 추출기가 처음 레포에만 센 커밋·테이블·DAG가 있다. 그래서 레포 합으로는 조금 적을 수 있다(기록만).
- [ ] **Step 4:** → PASS(12개), 3.10 PASS, 전체 PASS.
- [ ] **Step 5:** `git add lv-stat/service/s2/subset.py lv-stat/service/tests/test_subset.py` → `git commit -m "feat(lv-stat): 레포 부분집합으로 카테고리 LV를 다시 계산(기술별 LV 재료)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 25 (B10): 프로필 2판의 1단계(analyze) + CONTRACT 프로필

**Files:**
- Modify:
  - `lv-stat/service/analyze.py`
    - 상수 `METHOD`·`CALC`, 함수 `run_step`·`_finish`·`analyze`
    - 새 `SCHEMA`·`NULL_ENTRY`·`PHASE2_STATE`·`profile_v2`·`_v2_check`·`_defs`
    - D2가 먼저 이 파일을 고치므로 함수 이름으로 찾는다.
  - `lv-stat/service/CONTRACT.md`: 절 `## profiles/<profileKey>.json`
  - `lv-stat/service/tests/test_analyze.py`: `check_profile`, `run_analyze`(`defs_path=write_mini_defs(self.tmp)`를 넘김)
- Test: `lv-stat/service/tests/test_profile_v2.py`

**Interfaces:**
- Consumes:
  - B9 `subset.variables`·`ai_tool`
  - B8 `techtags.BRANCH_KEYS`(S2DIR에서 부름, 맨 위가 순수)
  - `s2fixture.write_mini_defs`·`MINI_VERSION`
  - A1 `defs.load(path=None) -> Defs`
    - `.dict_version`·`.kinds`만 쓴다.
    - 처음 쓸 때 `_defs(path)`로 읽고 경로마다 한 번 둔다.
    - 정의 파일을 읽지 못하면 분석 오류다. 잘못된 정의가 배포되지 않게 A10 자체 점검이 막는다.
- Produces:
  - `METHOD = 'lv-stat-s2-20261128'`, `SCHEMA = 'lv-stat-profile/2'`, `NULL_ENTRY = {'lv': None, 'unknown': 0, 'repos': 0}`, `PHASE2_STATE = 'phase2.json'`
  - `run_step(script, home, timeout, poll=None, pid=PID, args=()) -> (bool, str)`: argv는 `[python, -I, -B, s2/<script>, pid, *args]`이고, 나머지는 그대로다.
  - `_finish(home, deadline, notes) -> (categories, variables, ai_tool)`: CALC가 `{"categories": calc.calc_person(pid), "variables": subset.variables(d), "aiTool": subset.ai_tool(d)}`를 찍는다. 모양이 다르면 ValueError다.
  - `profile_v2(job, login, repos, categories, variables, ai_tool, D, phase2) -> dict`
    - v1 칸은 모두 둔다. 그리고 다음을 더한다.
      - `schema` 2판, `dictVersion`(= `D.dict_version`), `phase2`
      - `usedTechs: []`, `detectable: {}`, `aiTool`
    - 카테고리마다 더하는 칸
      - `variables`, `byTech: {}`
      - `byKind`: 정의의 종류 중 그 C가 categories에 있고 `ai_tool`이 아닌 것마다 `NULL_ENTRY`
      - `byBranch`: BRANCH_KEYS의 그 C 갈래마다 `NULL_ENTRY`
      - C ≠ L이면 `byLanguage: {}`
  - `analyze(job, work_root, deadline, progress, clone_fn=clone, phase2=False, defs_path=None) -> dict`
    - phase2가 참이고 성공하면 `<work_root>/<id>`를 지우지 않는다. 그리고 `phase2.json`을 쓰고 프로필에 `phase2: "running"`을 둔다.
      - `phase2.json` = `{"schema": "lv-stat-phase2/1", "jobId", "namespace", "subjectId", "queuedAt": now_iso(), "usedS": 0, "step": "start", "queue": [], "next": 0}`
    - 그 밖(거짓·실패)은 지금처럼 지운다. 성공이면 `phase2: "skipped"`다.
- [ ] **Step 1: 실패하는 시험**
  - test_analyze `check_profile`을 2판 모양으로 바꾼다.
    - 칸 집합 = v1 + `dictVersion phase2 usedTechs detectable aiTool`
    - 카테고리 칸 + `variables byTech byKind byBranch`, C ≠ L이면 `byLanguage`도
    - `method == "lv-stat-s2-20261128"`
  - `test_profile_v2.py` class `ProfileV2Test`(test_analyze 준비를 다시 쓴다):
```python
NULL = {"lv": None, "unknown": 0, "repos": 0}
def test_phase1_profile_v2_shape(self):
    p = 「test_analyze_end_to_end_synthetic와 같은 계정·레포」로 analyze(..., defs_path=write_mini_defs(self.tmp))
    self.assertEqual((p["schema"], p["phase2"], p["usedTechs"], p["detectable"]), ("lv-stat-profile/2", "skipped", [], {}))
    self.assertEqual(p["dictVersion"], MINI_VERSION)
    self.assertEqual(p["aiTool"], {"prStage": 0, "trace": False})
    L = p["categories"]["L"]
    self.assertEqual(L["variables"]["prog.commits:Python"], {"value": 3, "stage": 1, "unknown": False})
    self.assertEqual(L["byKind"], {"language": NULL})
    self.assertEqual(p["categories"]["D"]["byKind"], {k: NULL for k in ("baas", "nosql", "rdbms")})
    self.assertEqual(p["categories"]["A"]["byKind"], {"llm_api": NULL})                # ai_tool은 줄 규칙 7이 맡아 칸이 없다
    self.assertEqual(p["categories"]["B"]["byBranch"], {b: NULL for b in ("async", "batch", "realtime", "external")})
    self.assertEqual(p["categories"]["F"]["byBranch"].keys(), {"external", "mobile"})
    self.assertNotIn("byLanguage", L); self.assertEqual(p["categories"]["B"]["byLanguage"], {})
def test_phase2_keeps_work_folder_and_state(self):
    p = analyze(..., phase2=True, defs_path=MINI); st = read_json(<home>/phase2.json)
    self.assertEqual(p["phase2"], "running")
    self.assertEqual({k: st[k] for k in ("schema", "jobId", "usedS", "step", "queue", "next")}, {"schema": "lv-stat-phase2/1", "jobId": job["id"], "usedS": 0, "step": "start", "queue": [], "next": 0})
def test_phase2_failure_still_removes_folder(self):   # 레포 없음 UserError + phase2=True → 작업 폴더 없음
def test_v2_shape_rejected(self):                     # _v2_check: stage 7, value "x", unknown 1 → ValueError
def test_contract_lists_profile_v2_fields(self):      # CONTRACT.md '## profiles/<profileKey>.json' 절에 '"schema": "lv-stat-profile/2"'와
                                                      # dictVersion·phase2·usedTechs·detectable·aiTool·variables·byTech·byKind·byBranch·byLanguage
```
- [ ] **Step 2:** `시험(test_profile_v2.py)` → FAIL(`KeyError: 'dictVersion'` 등). `시험(test_analyze.py)` → FAIL(칸 집합 다름).
- [ ] **Step 3: 구현** — 시그니처대로 쓴다. CONTRACT.md `## profiles/<profileKey>.json` 절을 2판으로 바꾼다.
  - 예시 JSON(위 칸)
  - 칸 설명
    - 묶음은 `{lv, unknown, repos}`다. lv null은 '모름'이지 0이 아니다.
    - 1단계에서 detectable·usedTechs가 비는 까닭
    - phase2 네 상태의 뜻
    - variables 이름 = 추출기 변수 id
    - byKind는 정의 종류 중 그 C의 것(ai_tool 뺌)이다. L byKind는 구성 언어의 L LV 중 최고다.
    - method 2판
  - 옛 1판은 웹이 계속 읽는다.
  - 경쟁자 평균 안내 문장은 이 작업에서 쓰지 않는다(C7이 쓴다, R19).
- [ ] **Step 4:** test_profile_v2·test_analyze·test_worker → PASS, 3.10 PASS, 전체 PASS.
- [ ] **Step 5:** `git add lv-stat/service/analyze.py lv-stat/service/CONTRACT.md lv-stat/service/tests/test_analyze.py lv-stat/service/tests/test_profile_v2.py` → `git commit -m "feat(lv-stat): 프로필 2판 1단계(변수 값·AI 도구 값·기술별 자리)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 26 (B11): 기술별 계산 2단계 (`phase2.py`, 고침 4) + CONTRACT 2단계 — Review Focus 2(작업자 쪽)

**Files:**
- Create: `lv-stat/service/phase2.py`
- Modify:
  - `lv-stat/service/CONTRACT.md`: 새 절 `## 기술별 계산 (2단계)`
  - `lv-stat/service/tests/s2fixture.py`: `fastapi_api(prefix="py", date="2026-02-04", folder="")` 더함
    - `requirements.txt`: fastapi·sqlalchemy, 내 줄
    - `main.py`: `@app.get('/items{i}')` + `def items{i}(db: Session = Depends(get_db)):` + `    return db.query(Item).all()`을 20개
- Test: `lv-stat/service/tests/test_phase2.py`

**Interfaces:**
- Consumes:
  - B10 `analyze.run_step(script, home, timeout, poll=None, pid=PID, args=())`·`TIMED_OUT`·`PHASE2_STATE`·`NULL_ENTRY`·`PID`·`_finish`·`profile_v2`
  - B8 tags.json·CLI·`Units`·`BRANCH_KEYS`, B9 subset CLI
  - A1 `defs.load`
  - A2 `lines.SCHEMA_LINE`. 시험은 `lines.make_record`·`LineStore`·`line_key`를 쓴다.
  - `worker.write_json`(인자로 받음)
- Produces:
  - `BUDGET_S = 600`: 「Claude 임시값」, 설계 5.3의 10분. 2단계에 쓴 시간의 합이다.
  - `VPID_MAX = 98`(P02~P99), `ZERO_ENTRY = {'lv': 0.0, 'unknown': 0, 'repos': 0}`
  - `line_targets(lines_dir) -> collections.Counter`
    - 읽는 기록: 이름이 `^[0-9a-f]{64}\.json$`이고 `schema == "lv-stat-line/1"`, `status == "mapped"`인 것만이다. cause가 있어도 읽는다. postings.json·report.json·깨진 파일·다른 이름은 건너뛴다.
    - 키 `(field, C, key)`
      - C ≠ L인 이름: kind `language`면 `byLanguage`, 아니면 `byTech`. 관계 `example`이면 `("byKind", C, kind)`도 더한다.
      - kinds → `byKind`, branches → `byBranch`
    - 기록마다 한 번 센다.
  - `plan(tags, profile, targets, D) -> (cheap, fixed, queue)`
    - cheap = `[{"id": [field, C, key], "c": C, "units": [...]}]`(subset 요청)
    - fixed = `{(field, C, key): 항목}`
    - queue = `[{"ids": [...], "units": [...]}]`(B 가상 사람 묶음)
  - `make_virtual(home, vpid, units, tags)`
  - `run(home, profile_path, lines_dir, should_yield, write_json, defs_path=None, clock=time.monotonic) -> 'done' | 'cut' | 'paused' | 'stale' | 'skipped'`
  - `pending(work_root) -> list[tuple[str, dict]]`: phase2.json이 있는 작업 폴더, queuedAt 이른 차례
  - `cut(home, profile_path, write_json)`
- [ ] **Step 1: 실패하는 시험** — class `Phase2Test`
  - setUpModule: 임시 LV_S2_HOME으로 s2lib를 먼저 불러 둔다.
  - 준비 `run_phase2(people, lines, ...)`의 차례:
    1. `build_person` → `run_rules`
    2. `analyze._finish` → `analyze.profile_v2(..., "running")`을 `data/profiles/<key>.json`에 쓴다.
    3. `<home>/phase2.json`을 쓴다.
    4. 줄 기록을 A2로 `data/lines/`에 쓴다.
```python
nm = lambda name, kind, c, rel="all": {"name": name, "kind": kind, "category": c, "relation": rel}
def mapped(names=(), kinds=(), branches=()):
    cats = sorted({x["category"] for x in (*names, *kinds, *branches)}, key="LOBEDFA".index)
    return {"status": "mapped", "reason": None, "categories": cats, "names": list(names), "kinds": list(kinds),
            "branches": list(branches), "aiTool": False, "source": "rule"}
MAP_V, T0 = "2000-01-01.1/2000-01-01.1", "2026-11-28T00:00:00Z"
# 줄 기록: store = lines.LineStore(data); store.write(lines.make_record(lines.line_key(f"지어낸 줄 {i}"), fields, MAP_V, T0))
PEOPLE = [("api", express_api()), ("py", fastapi_api()), ("web", react_web())]
LINES = [mapped([nm("Express", "backend_framework", "B")]),
         mapped([nm("FastAPI", "backend_framework", "B"), nm("JavaScript", "language", "B")])]
MONO = express_api(prefix="m api", folder="svc") + fastapi_api(prefix="m py", folder="py")

def test_done_values_equal_single_repo_people(self):
    state, p = self.run_phase2(PEOPLE, LINES)
    api_only, py_only = self.phase1_categories([("api", express_api())]), self.phase1_categories([("py", fastapi_api())])
    self.assertEqual((state, p["phase2"]), ("done", "done"))
    B = p["categories"]["B"]
    self.assertEqual(B["byTech"]["Express"], {"lv": api_only["B"]["lv"], "unknown": api_only["B"]["unknown"], "repos": 1})
    self.assertEqual(B["byTech"]["FastAPI"], {"lv": py_only["B"]["lv"], "unknown": py_only["B"]["unknown"], "repos": 1})
    self.assertEqual(B["byLanguage"]["JavaScript"]["repos"], 2)                     # api·web
    self.assertEqual(p["categories"]["D"]["byTech"]["MongoDB"], {"lv": api_only["D"]["lv"], "unknown": api_only["D"]["unknown"], "repos": 1})
    self.assertEqual(p["categories"]["F"]["byTech"]["React"]["repos"], 1)
    self.assertLessEqual({"Express", "FastAPI", "JavaScript"}, set(p["detectable"]["B"]))
    self.assertFalse(os.path.exists(self.home))                                     # 끝나면 작업 폴더를 지움
def test_uncomputed_names_are_null_and_never_detectable(self):   # Review Focus 2(작업자 쪽): 거짓 0 금지
    state, p = self.run_phase2(PEOPLE, LINES[:1])                                   # 줄에 Python·FastAPI 없음 → 그 B 가상 사람 안 돎
    self.assertEqual(p["categories"]["B"]["byLanguage"]["Python"], {"lv": None, "unknown": 0, "repos": 1})
    self.assertNotIn("Python", p["detectable"]["B"]); self.assertNotIn("FastAPI", p["detectable"]["B"])
def test_budget_cut_leaves_null_entries(self):                    # 가짜 clock: run_step 기록에 첫 'subset.py'가 생긴 뒤부터 601을 돌려줌
    state, p = self.run_phase2(PEOPLE, LINES, clock=after_subset(601))
    self.assertEqual((state, p["phase2"]), ("cut", "cut"))
    self.assertEqual(p["categories"]["B"]["byTech"]["Express"], {"lv": None, "unknown": 0, "repos": 1})
    self.assertNotIn("Express", p["detectable"]["B"])
    self.assertEqual(phase2.BUDGET_S, 600)
def test_yield_pauses_and_resumes_same_result(self):              # should_yield가 처음 B 묶음 앞에서 참 → 'paused', 다시 부르면 'done'이고 값은 한 번에 돈 것과 같음
def test_newer_profile_is_not_overwritten(self):                  # 꼬리표 뒤 프로필 jobId를 바꿔 두면 'stale', 프로필 그대로, 작업 폴더 지움(apply가 쓸 때마다 다시 읽음)
def test_no_line_records_backend_null_others_filled(self):        # lines 폴더 없음 → 'done', B 가상 사람 0번, D byTech MongoDB는 값
def test_same_subset_runs_virtual_person_once(self):              # PEOPLE[:2], 줄에 Express·JavaScript(B) → 둘 다 단위 ["01-api"] → index/P02만(run_step 기록)
def test_shortcuts_need_no_virtual_person(self):                  # 모든 단위 = 1단계 B, 게이트 통과·대기 레포가 없는 부분집합 = {"lv": 0.0, "unknown": 0, ...}
def test_line_targets_reads_only_line_records(self):              # R13
    K = [lines.line_key(f"지어낸 줄 {i}") for i in range(3)]
    store.write(lines.make_record(K[0], mapped([nm("Express", "backend_framework", "B"), nm("JavaScript", "language", "B"), nm("JavaScript", "language", "L")]), MAP_V, T0))
    store.write(lines.make_record(K[1], mapped([nm("MongoDB", "nosql", "D", "example")], [{"kind": "rdbms", "category": "D"}],
                                               [{"branch": "async", "category": "B"}]), MAP_V, T0))
    store.write(lines.make_record(K[2], mapped([nm("Express", "backend_framework", "B")]), MAP_V, T0, cause="no_key"))   # 대체 답도 센다
    store.write_index({}, T0); store.write_report({"schema": "lv-stat-report/1"})
    # 날 파일: '<"a" * 64>.json' = {"schema": "other/1", 위 K[0]과 같은 칸} · '<"b" * 64>.json' = '{' · 'notes.json' = 줄 기록 모양
    self.assertEqual(phase2.line_targets(store.dir), collections.Counter({("byTech", "B", "Express"): 2, ("byLanguage", "B", "JavaScript"): 1,
        ("byTech", "D", "MongoDB"): 1, ("byKind", "D", "nosql"): 1, ("byKind", "D", "rdbms"): 1, ("byBranch", "B", "async"): 1}))
def test_plan_o_zero_for_name_used_elsewhere(self):              # 같은 프로세스, 합성 tags·MINI 정의
    tags = {"repos": ["r1"], "units": {"r1": ["r1"]}, "folders": {"r1": ""}, "gate": {"passed": [], "pending": []},
            "used": {"B": {"S3": ["r1"]}}, "languages": {}, "kinds": {}, "branches": {}, "usedTechs": ["S3"],
            "detectable": {"O": ["S3"], "B": ["S3"]}}
    cheap, fixed, queue = phase2.plan(tags, {"categories": {"L": {"languages": {}}, "B": {"lv": 0.0, "unknown": 0}}}, collections.Counter(), D)
    self.assertEqual(fixed[("byTech", "O", "S3")], {"lv": 0.0, "unknown": 0, "repos": 0})   # 배포 근거 없음 → 0(W1의 '모름'이 아님)
    self.assertEqual(fixed[("byTech", "B", "S3")], {"lv": 0.0, "unknown": 0, "repos": 1})   # 게이트 레포 없음
    self.assertEqual(queue, [])
def test_make_virtual_filters_monorepo_folders(self):             # R20
    home = build_person(self.tmp, [("mono", MONO)]); run_rules(home); run_s2(home, "techtags.py", MINI); tags = out_json(home, "tags.json")
    phase2.make_virtual(home, "P02", ["01-mono/svc"], tags); rec = read_json(<home>/index/P02/01-mono.json)
    self.assertTrue(rec["files"] and all(f["path"].startswith("svc/") for f in rec["files"]))
    self.assertTrue(rec["commits"] and all(x["path"].startswith("svc/") for c in rec["commits"] for x in c["files"]))
    self.assertEqual(read_json(<home>/index/P02/person.json)["repo_keys"], ["01-mono"])
    phase2.make_virtual(home, "P03", ["01-mono/py", "01-mono/svc"], tags)
    self.assertEqual(read_json(<home>/index/P03/01-mono.json), read_json(<home>/index/P01/01-mono.json))   # 모든 단위 = 그대로
def test_monorepo_backend_by_folder(self):                         # R20: B는 빌드 폴더마다 따로 잰다
    state, p = self.run_phase2([("mono", MONO)], LINES, spy_virtual=made)   # made: make_virtual 기록 {vpid: units}
    self.assertEqual(state, "done"); self.assertEqual(sorted(made.values()), [["01-mono/py"], ["01-mono/svc"]])
    B = p["categories"]["B"]["byTech"]
    self.assertEqual((B["Express"]["repos"], B["FastAPI"]["repos"]), (1, 1))
    self.assertIsNotNone(B["Express"]["lv"]); self.assertIsNotNone(B["FastAPI"]["lv"])
def test_contract_documents_phase2(self):                         # CONTRACT.md '## 기술별 계산 (2단계)'에 '10분'·'cut'·'skipped'·'빌드 폴더'
```
- [ ] **Step 2:** `시험(test_phase2.py)` → FAIL `ModuleNotFoundError: No module named 'phase2'`.
- [ ] **Step 3: 구현** — 시그니처·시험이 정하지 않는 판단만 적는다.
  - run
    - 차례는 셋이다.
      1. 꼬리표(`techtags.py`)
      2. 값싼 계산(`subset.py` 한 번, O·E·D·F·A 항목)
      3. B 가상 사람: queue 묶음마다 `make_virtual` → `cat_backend_a.py`·`cat_backend_b.py`·`s2_final.py` → `subset.py` backend
    - phase2.json의 `step`(start|cheap|backend)·`next`·`usedS`로 이어 돈다.
    - should_yield는 묶음 사이에서만 본다('paused'). 남은 시간 = `BUDGET_S − usedS − 이번에 쓴 시간`이다.
    - 꼬리표·값싼 계산이 시간을 넘기면 'cut', 그 밖의 실패면 'skipped'다.
    - 가상 사람 묶음 하나가 실패하면 그 묶음은 NULL_ENTRY로 두고 다음 묶음으로 간다.
    - apply는 쓸 때마다 프로필을 다시 읽고, jobId가 같을 때만 쓴다. 다르면 'stale'이다(같은 사람의 새 분석이 프로필을 바꿈). 이때는 작업 폴더만 지운다.
    - end(state)
      - 같은 job이면 `phase2 = state`·detectable·usedTechs를 쓰고 작업 폴더를 지운다.
      - cut 뒤 남은 항목은 NULL_ENTRY(= 모름)다.
      - queue가 VPID_MAX를 넘어 잘렸으면 'cut'이다.
    - detectable[C] = tags.detectable[C] 중 그 C의 byTech·byLanguage 항목이 lv null인 이름을 뺀 것이다. usedTechs = tags.usedTechs다.
  - plan
    - C ∈ O·E·D·F·A: 아래 항목을 cheap으로 보낸다(단위는 subset이 레포로 바꾼다). 단위가 비면 요청 없이 fixed `ZERO_ENTRY`다.
      - byTech: used[C]의 이름마다
      - byKind: 정의 종류(C ∈ categories, ai_tool 아님)마다 `kinds[C][k]`
      - byBranch: BRANCH_KEYS의 C 갈래마다 `branches[C][b]`
      - byLanguage: languages의 언어마다
    - L: byKind만 낸다. 값 = 구성 언어의 profile `L.languages` 중 최고(없으면 0.0), repos = 그 언어 단위 수다. L byTech·byBranch는 `{}`다.
    - B: 항목마다 단위 S를 본다.
      - S가 모든 단위면 1단계 B 값(fixed)이다.
      - `repos_of(S)` ∩ (gate.passed ∪ gate.pending)가 비면(S가 비어도) `{"lv": 0.0, "unknown": 0, "repos": len(S)}`다.
      - 그 밖은 targets에 있으면 queue, 없으면 `NULL_ENTRY`(repos = len(S))다.
      - queue는 같은 S끼리 한 묶음이다. 줄 수가 많은 묶음부터, 같으면 첫 id 차례로 돈다.
    - O 0 항목: tags.detectable["O"]에 있고 usedTechs에 있지만 used["O"]에 없는 이름은 `byTech.O[이름] = ZERO_ENTRY`다.
      - 까닭 1: O의 이름은 배포 근거로만 잰다(부록 A 23번).
      - 까닭 2: 다른 카테고리에서 쓴 이름을 웹 W1이 O에서 '모름'으로 보지 않게 한다.
  - make_virtual: `index/<vpid>/`에 레포마다 P01 색인을 둔다.
    - 그 레포의 단위를 모두 골랐으면 hard link한다(안 되면 복사).
    - 일부만 골랐으면 새 파일을 쓴다.
      - files: `Units.of(경로)`가 고른 단위와 겹치는 것(공유 파일 포함)
      - commits: 남은 파일을 바꾼 커밋만, files도 그만큼. git이 따옴표로 감싼 경로가 있는 커밋은 남긴다.
    - person.json은 pid·repo_keys만 바꾼다. 레포 키는 그대로라 가상 사람의 by_repo도 레포 키다.
  - CONTRACT.md 새 절 `## 기술별 계산 (2단계)`에 적을 것
    - 2단계가 하는 일: 꼬리표 → 값싼 계산 → B 가상 사람
    - 10분 「Claude 임시값」
    - 대상: B만 줄 대상으로 제한하고, 나머지는 쓴 이름 전부
    - 모노레포 빌드 폴더 단위: B만 폴더로 세고, 나머지는 레포로 센다(R35). 알려진 섞임: 같은 레포 안 두 백엔드는 B 값 안의 D 깊이·O를 레포 것으로 같이 쓴다
    - 잘린·안 잰 항목은 lv null이다
    - O 0 항목, detectable 규칙
    - 'running'인 동안 기술별 값은 아직 없다. 웹 표시는 웹 절이 정한다.
- [ ] **Step 4:** → PASS(13개), 3.10 PASS, 전체 PASS.
- [ ] **Step 5:** `git add lv-stat/service/phase2.py lv-stat/service/CONTRACT.md lv-stat/service/tests/s2fixture.py lv-stat/service/tests/test_phase2.py` → `git commit -m "feat(lv-stat): 기술별 LV 2단계(꼬리표·부분집합·백엔드 가상 사람, 빌드 폴더 단위, 10분 상한)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 27 (B12): 작업자 순서 — 다음 분석의 1단계 먼저, 다시 시작 (worker.py) + CONTRACT 작업자

**Files:**
- Modify:
  - `lv-stat/service/worker.py`: 함수 `recover`·`process`·`_run`, 새 `PENDING_MAX`·`_profile_path`·`_cut_overflow`·`_phase2_slice`. A10이 먼저 이 파일을 고치므로 함수 이름으로 찾는다.
  - `lv-stat/service/CONTRACT.md`: 절 `## 작업자 실행`
  - `lv-stat/service/tests/test_worker.py`
    - `MainTest.main`의 가짜 analyze가 `**kw`를 받게 한다. `process`가 `phase2=True`를 넘기기 때문이다.
    - 새 class `Phase2ScheduleTest`

**Interfaces:**
- Consumes:
  - A10 `start_mapping`과 `_run` 안의 매핑 자식 거두기·끝내기(R9: A10 → B12)
  - B10 `A.analyze(..., phase2=True)`
  - B11 `phase2.pending`·`run`·`cut`
- Produces:
  - `PENDING_MAX = 2`: 「Claude 임시값」, 기다리는 2단계 수. 넘으면 가장 오래된 것을 cut한다. 작업 폴더가 운영 웹과 같은 디스크이기 때문이다.
  - `process()`는 진짜 analyze를 `phase2=True`로 부른다. 시험용 `analyze_fn`은 그대로다.
  - `recover()`는 `profiles/*.json` 중 `phase2 == "running"`을 `"skipped"`로 바꾼다. work를 비우므로 이어 돌 수 없다.
  - `--once`는 그 요청의 2단계를 끝까지 돌리고 끝난다.
- [ ] **Step 1: 실패하는 시험** — class `Phase2ScheduleTest(Base)`. 도우미 `run_main(...)`이 `worker.main`을 돌린다. 가짜는 넷이다.
  - `A.analyze`: work/<id>/phase2.json을 쓰고 v2 모양 프로필(phase2 running)을 돌려준다.
  - `phase2.run`·`phase2.cut`: 차례를 기록한다.
  - `worker.start_mapping`: `lambda root: None`. 진짜 매핑 자식도 127.0.0.1:18081 요청도 없다(R9).
  - `time.sleep`: n번째에 StopLoop.
```python
def test_recover_marks_running_phase2_skipped(self):    # 프로필 phase2 running·done 둘 → recover → skipped·done
def test_queued_phase1_runs_before_pending_phase2(self):
    # 요청 A·B를 넣고 run_main(stop_after_sleeps=1) → 차례 == ["1:A", "1:B", "2:A", "2:B"]
def test_phase2_yields_when_a_job_is_queued(self):
    # 가짜 run이 should_yield()를 부르는 사이 요청 C를 넣어 두면 참 → 'paused' → 다음 차례 "1:C" → 다시 "2:A"
def test_pending_overflow_cuts_oldest(self):             # 기다리는 2단계 2개 + 새 요청 → phase2.cut이 가장 이른 것에 한 번
def test_once_runs_phase2_to_end(self):                  # --once: 1단계 뒤 phase2.run(should_yield는 늘 거짓) 한 번, rc 0
def test_fake_analyze_without_state_has_no_phase2(self):  # MainTest의 가짜(phase2.json 없음) → phase2.run 0번
def test_contract_documents_worker_order(self):          # CONTRACT.md '## 작업자 실행'에 '1단계'·'2단계'·'PENDING_MAX'(또는 '2개')·'--once'
```
- [ ] **Step 2:** `python3 -m unittest discover -s lv-stat/service/tests -p 'test_worker.py' -k Phase2ScheduleTest -v` → FAIL(`AttributeError: module 'worker' has no attribute 'phase2'`).
- [ ] **Step 3: 구현** — 시험이 정하지 않는 판단만 적는다(R25).
  - `_run`(반복 모드)
    - `recover(dirs)` 다음에 A10의 매핑 자식을 띄운다.
    - 고리를 돌 때마다 매핑 자식을 거둔다(A10). `finally`에서 아직 돌고 있으면 끝낸다(A10).
    - 매핑 자식과 2단계는 같은 작업자 메모리 묶음(512MB) 안에서 함께 돈다.
  - 대기 요청이 있을 때
    - 먼저 `_cut_overflow`: 기다리는 2단계가 PENDING_MAX개 이상이면 가장 이른 것부터 `phase2.cut`한다.
    - 그다음 `process`. `--once`면 그 요청의 2단계를 끝까지(should_yield 늘 거짓) 돌리고 끝낸다.
  - 대기 요청이 없고 기다리는 2단계가 있을 때
    - 가장 이른 것 한 조각을 돌린다(`_phase2_slice`).
    - should_yield는 대기 요청이 생겼는지다.
    - 조각의 예외는 종류만 로그에 남기고 `phase2.cut`한다.
  - 둘 다 없으면 쉰다.
  - `_phase2_slice`의 인자: profile_path = `_profile_path(dirs, state)`(= `profiles/<profile_key(namespace, subjectId)>.json`), lines_dir = `<data-dir>/lines`, write_json = `write_json`.
  - CONTRACT.md `## 작업자 실행`에 더할 것
    - 1단계: 지금 분석. 끝나면 요청 done.
    - 2단계: 기술별, 10분.
    - 대기 요청의 1단계가 늘 먼저 돈다.
    - 기다리는 2단계는 2개까지다(「Claude 임시값」).
    - 다시 시작하면 2단계는 skipped다.
    - `--once`는 2단계까지 돈다.
    - 시작 때 띄운 줄 매핑 자식(A10)과 함께 돈다.
- [ ] **Step 4:** → PASS(7개 + 지금 시험 전부), 3.10 PASS, 전체 PASS.
- [ ] **Step 5:** `git add lv-stat/service/worker.py lv-stat/service/CONTRACT.md lv-stat/service/tests/test_worker.py` → `git commit -m "feat(lv-stat): 작업자가 다음 분석의 1단계를 먼저 돌리고 기술별 2단계는 그 뒤에" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`

---


---

## 파트 C — 웹 (`frontend/`)

> 번호 구분: **Task C1~C10**은 이 파트의 작업이고, **약속 C1~C6**은 계획 머리의 영역 사이 약속이다.

먼저 읽기: `frontend/AGENTS.md`대로 `frontend/node_modules/next/dist/docs/01-app/01-getting-started/15-route-handlers.md`, `01-app/03-api-reference/03-file-conventions/route.md`, `…/02-route-segment-config/runtime.md`를 읽는다. 이 판(next 16.3.6, `cacheComponents` 꺼짐)에서 확인한 것:
- GET handler는 v15부터 기본이 동적이다.
- `export const runtime = "nodejs"`는 그대로 쓸 수 있다.
- `Response.json`과 `new URL(request.url).searchParams`를 쓴다(1판 route와 같은 꼴).

시험 배치:
- **위치는 줄 번호가 아니라 함수·시험·절 이름으로 잡는다.** 앞 작업(D1, A·B, 앞의 C 작업)이 같은 파일을 고친다.
- **새 계약 시험 파일** `frontend/tests/lv-stat-lines-contract.spec.ts`는 Task C2가 만들고 `frontend/playwright.contract.config.ts`의 `testMatch`에 더한다.
  - 머리는 1판 파일과 같다: 모듈 맨 위에서 `registerHooks`로 `"server-only"`를 `next/dist/compiled/server-only/empty`로 잇고, `test.afterAll`에서 해제한다.
  - 1판 파일의 `closedPort`·`captureErrors`를 그대로 옮긴다.
  - 시험할 모듈은 describe의 `beforeAll`에서 동적 import한다(모듈이 없을 때 그 describe만 실패하게).
- **route의 로그인·관리자 확인**은 1판 시험처럼 바꾼다: `registerHooks`로 그 route가 부르는 `@/lib/server/store`·`@/lib/server/notices`만 임시 `.cjs`로 잇는다(`context.parentURL?.endsWith("/app/api/…/route.ts")`).
- **합성 자료**는 `frontend/tests/fixtures/lv-stat-v2.ts`에 둔다. spec 이름이 아니라 시험으로 모이지 않는다. 두 계약 파일과 e2e가 같이 쓴다. 모든 값은 지어낸 것이고, 공고 글·실제 계정은 없다. 종류 이름은 정의 파일 그대로 쓴다(`backend_framework`·`frontend_framework` 등, `framework`라는 종류는 없다).
- **1판 시험은 그 자리에서 고친다**: `tests/lv-stat-contract.spec.ts`의 describe `store`·`profile levels`, e2e `tests/lv-stat-analysis.spec.ts`의 describe `analysis screen`.
- 명령(모두 레포 뿌리의 `frontend/`에서):
  - 새 계약: `npx playwright test --config=playwright.contract.config.ts tests/lv-stat-lines-contract.spec.ts -g "<describe>"`
  - 1판 계약: `npx playwright test --config=playwright.contract.config.ts tests/lv-stat-contract.spec.ts -g "<describe>"`
  - e2e: `npx playwright test tests/lv-stat-analysis.spec.ts -g "<test>"` (playwright 설정이 dev 서버를 `CAREER_LV_STAT=on`으로 띄운다)
  - 타입: `npm run typecheck`

---


### Task 28 (C1): 프로필 2판 읽기(1판도 그대로)

**Files:**
- Modify: `frontend/types/lv-stat.ts`
  - `LvProfile` 뒤에 2판 타입을 더한다.
  - `LvProfile`은 1판 그대로 둔다. 1판 코드(분석 칸)와 시험의 타입을 바꾸지 않으려는 것이다.
- Modify: `frontend/lib/server/lv-stat.ts`
  - `readProfile`의 반환 타입.
  - `isProfileOf`.
  - 파일 끝 도움 함수(`readJson`·`isRecord`·`isLevel`·`isCount`·`isTime`·`isStrings`·`isOneOf`·`isMissing`)에 `export`를 붙인다.
- Modify: `frontend/lib/lv-stat/score.ts`
  - `scoreKeyword`·`programmingValue`의 `profile` 형을 `Pick<LvProfile, "categories">`로 넓힌다. 몸통은 그대로다.
  - 이것을 고른 까닭: `readProfile`이 `LvAnyProfile`을 돌려주면 1판 `lib/server/profile-levels.ts`가 그 값을 `scoreKeyword`에 넘겨 타입 검사가 깨진다. `Pick`이면 2판의 `categories`도 들어간다. 그래서 profile-levels.ts는 이 작업에서 고치지 않는다(Task C5가 다시 쓴다).
- Create: `frontend/tests/fixtures/lv-stat-v2.ts`
- Test: `frontend/tests/lv-stat-contract.spec.ts`
  - describe `store`의 시험 `readProfile ignores other subjects and bad schema`에서 schema 목록을 고친다.
  - 시험 2개를 더한다.
- Docs: `lv-stat/service/CONTRACT.md` — `## jobs/<jobId>.json` 절의 `LV profile ignored` 줄.

**Interfaces:**
- Consumes: 약속 C3.
- Produces:
```ts
// frontend/types/lv-stat.ts
export type LvPhase2 = "done" | "running" | "cut" | "skipped";
export interface LvSubLevel { lv: number | null; unknown: number; repos: number }
export interface LvVariable { value: number | null; stage: number | null; unknown: boolean }
export interface LvBreakdown {
  variables?: Record<string, LvVariable>;
  byTech: Record<string, LvSubLevel>;
  byKind: Record<string, LvSubLevel>;      // 키는 정의 파일의 종류 이름(backend_framework·rdbms·cloud …)
  byBranch: Record<string, LvSubLevel>;
}
export interface LvCategoryV2 extends LvCategory, LvBreakdown { byLanguage: Record<string, LvSubLevel> }
export interface LvProgrammingCategoryV2 extends LvProgrammingCategory, LvBreakdown {}
export interface LvProfileV2 extends Omit<LvProfile, "schema" | "categories"> {
  schema: "lv-stat-profile/2"; dictVersion: string; phase2: LvPhase2;
  categories: Record<Exclude<LvCategoryCode, "L">, LvCategoryV2> & { L: LvProgrammingCategoryV2 };
  usedTechs: string[]; detectable: Partial<Record<LvCategoryCode, string[]>>;
  aiTool: { prStage: number; trace: boolean };
}
export type LvAnyProfile = LvProfile | LvProfileV2;
```
  - `readProfile(namespace: string, subjectId: string): Promise<LvAnyProfile | null>`
  - 이제 export한다(몸통은 그대로, Task C2가 쓴다): `readJson`, `isRecord`, `isLevel`, `isCount`, `isTime`, `isStrings`, `isOneOf`, `isMissing`.
  - `scoreKeyword(profile: Pick<LvProfile, "categories">, keyword: { text: string; categoryCodes: string[] })`
  - fixture: `sub`, `v2Profile`, `v1Profile` (아래).

- [ ] **Step 1: 실패하는 시험**

  fixture를 먼저 만든다. 뒤 작업(C3~C7)의 기대값이 모두 이 값에서 나온다.
```ts
// frontend/tests/fixtures/lv-stat-v2.ts — 합성 자료(지어낸 값). 공고 글·실제 계정 없음.
export const sub = (lv: number | null, repos = 1): LvSubLevel => ({ lv, unknown: lv === null ? 1 : 0, repos });
const none = { byTech: {}, byKind: {}, byBranch: {}, byLanguage: {} };
export function v2Profile(subjectId = "synthetic-subject", patch?: (p: LvProfileV2) => void): LvProfileV2 {
  const p: LvProfileV2 = {
    schema: "lv-stat-profile/2", method: "lv-stat-s2-20261128", dictVersion: "2026-11-28.1", phase2: "done",
    labels: ["2단계 규칙", "LLM 보충 끔", "제안 기준", "본인 확인 안 됨"],
    namespace: "staging", subjectId, login: "synthetic-user", jobId: "00000000-0000-4000-8000-000000000002",
    analyzedAt: "2026-11-28T01:00:00.000Z", repos: { found: 2, analyzed: 2, failed: 0, notes: [] },
    categories: {
      L: { name: "프로그래밍 활용", lv: 3.5, unknown: 0, languages: { Java: 2.5, Python: 3.5 }, best: "Python", byTech: {}, byKind: {}, byBranch: {} },
      O: { name: "운영 배포", lv: 1.5, unknown: 0, ...none, byTech: { AWS: sub(1.0), Docker: sub(1.5, 2) }, byKind: { cloud: sub(1.0) } },
      // Redis는 항목이 lv null이다. 작업자는 이런 이름을 detectable에 넣지 않지만, 넣어도 웹은 모름으로 본다.
      B: { name: "백엔드 개발", lv: 2.0, unknown: 1, byTech: { Spring: sub(2.4), "Spring Boot": sub(2.4), Redis: sub(null) },
           byKind: { backend_framework: sub(2.4) }, byBranch: { async: sub(1.2) }, byLanguage: { Java: sub(2.2), Python: sub(0.8) } },
      E: { name: "데이터 엔지니어", lv: 0, unknown: 0, ...none },
      D: { name: "데이터베이스", lv: 3.0, unknown: 0, ...none, byTech: { MySQL: sub(2.6), PostgreSQL: sub(3.0) }, byKind: { rdbms: sub(3.0) } },
      F: { name: "프론트엔드 앱", lv: null, unknown: 2, ...none },
      A: { name: "AI 기술", lv: 1.0, unknown: 0, ...none, byTech: { LangChain: sub(1.0) }, byBranch: { llm: sub(1.0) } },
    },
    usedTechs: ["Java", "Python", "Spring", "Spring Boot", "Redis", "AWS", "Docker", "MySQL", "PostgreSQL", "LangChain", "React"],
    detectable: { O: ["AWS", "GCP", "Docker", "Kubernetes"], B: ["Spring", "Spring Boot", "Express", "Redis"], E: ["Kafka", "Airflow"],
                  D: ["MySQL", "PostgreSQL", "Redis", "MongoDB"], F: ["React", "Vue"], A: ["LangChain", "PyTorch"] },
    aiTool: { prStage: 0, trace: true },
  };
  patch?.(p);
  return p;
}
// v1Profile(subjectId = "synthetic-subject"): LvProfile — v2Profile과 같은 카테고리 lv·L.languages·best, 1판 칸만
// (schema "lv-stat-profile/1", method "lv-stat-s2-20261127").
```

  describe `store`에 더하는 시험:
```ts
test("readProfile reads v1 and v2 profiles", async () => {
  const v2 = v2Profile("subject-a");
  await writeJson(profileFile("staging", "subject-a"), v2);
  expect(await store.readProfile("staging", "subject-a")).toEqual(v2);
  await writeJson(profileFile("staging", "subject-a"), storedProfile("subject-a"));
  expect(await store.readProfile("staging", "subject-a")).toEqual(storedProfile("subject-a"));
  // 웹이 읽지 않는 칸(variables)과 모르는 칸은 모양을 보지 않는다. L에는 byLanguage가 없다.
  const loose = withField(withField(v2, "categories.B.variables", "아무 값"), "extra", 1);
  await writeJson(profileFile("staging", "subject-a"), loose);
  expect(await store.readProfile("staging", "subject-a")).toEqual(loose);
  expect(errors.calls).toEqual([]);
});
test("readProfile rejects v2 shapes the line score cannot read", async () => {
  const broken: [string, unknown][] = [
    ["dictVersion", undefined], ["phase2", "later"], ["usedTechs", "Java"], ["usedTechs", [1]],
    ["detectable", []], ["detectable.B", "Spring"], ["aiTool", undefined], ["aiTool.prStage", 6],
    ["aiTool.prStage", 1.5], ["aiTool.trace", "yes"], ["categories.B.byTech", undefined],
    ["categories.B.byTech.Spring", 2.4], ["categories.B.byTech.Spring.lv", 5.1], ["categories.D.byKind", undefined],
    ["categories.A.byBranch.llm.lv", "1.0"], ["categories.O.byLanguage", undefined],
    ["categories.L.byTech", undefined], ["categories.L.languages", undefined],
  ];
  for (const [field, value] of broken) {
    await writeJson(profileFile("staging", "subject-a"), withField(v2Profile("subject-a"), field, value));
    expect(await store.readProfile("staging", "subject-a"), `${field} = ${JSON.stringify(value)}`).toBeNull();
  }
  expect(new Set(errors.calls.map(([message]) => message))).toEqual(new Set(["LV profile ignored"]));
});
```
  - 시험 `readProfile ignores other subjects and bad schema`의 `for (const schema of ["lv-stat-profile/2", undefined])`를 `["lv-stat-profile/3", undefined]`로 바꾼다. 2판 schema는 이제 읽는다. 1판 모양에 2판 schema만 붙인 파일은 위 시험이 본다.
- [ ] **Step 2: 실행 → FAIL**
  - 명령: `npx playwright test --config=playwright.contract.config.ts tests/lv-stat-contract.spec.ts -g "readProfile"`
  - 예상: `readProfile reads v1 and v2 profiles`가 `expect(received).toEqual(expected)`에서 received `null`로 실패한다.
- [ ] **Step 3: 구현**
  - `isProfileOf(value, namespace, subjectId): value is LvAnyProfile`는 두 schema 모두 지금의 1판 확인을 한다.
  - `"lv-stat-profile/2"`이면 웹이 읽는 칸만 더 본다:
    - `dictVersion`: 글자.
    - `phase2`: `LvPhase2` 넷 중 하나.
    - `usedTechs`: `isStrings`.
    - `detectable`: `isRecord`이고 모든 값이 `isStrings`.
    - `aiTool`: `prStage`는 0~5 정수, `trace`는 boolean.
    - 7칸마다 `byTech`·`byKind`·`byBranch`, L이 아닌 칸은 `byLanguage`도: `isRecord`이고 모든 값이 `isRecord(v) && (v.lv === null || isLevel(v.lv))`.
  - `variables`·`unknown`·`repos`는 보지 않는다.
  - `score.ts`: `scoreKeyword`·`programmingValue`의 인자 형만 `Pick<LvProfile, "categories">`로 바꾼다.
  - CONTRACT.md `## jobs/<jobId>.json` 절의 `LV profile ignored` 줄 끝에 더한다: "웹은 `lv-stat-profile/1`과 `/2`를 모두 읽는다. 2판은 웹이 읽는 칸(`dictVersion`·`phase2`·`usedTechs`·`detectable`·`aiTool`, 카테고리마다 `byTech`·`byKind`·`byBranch`, L이 아닌 카테고리의 `byLanguage`, 그 안의 `lv`)만 모양을 본다."
- [ ] **Step 4: 실행 → PASS**
  - 같은 명령 → `store` 시험 전체 PASS.
  - `npm run typecheck` PASS. `Pick` 덕분에 1판 profile-levels.ts는 고치지 않아도 지난다.
- [ ] **Step 5: commit**
  - `git add frontend/types/lv-stat.ts frontend/lib/server/lv-stat.ts frontend/lib/lv-stat/score.ts frontend/tests/fixtures/lv-stat-v2.ts frontend/tests/lv-stat-contract.spec.ts lv-stat/service/CONTRACT.md`
  - `git commit -m "feat(frontend): LV 프로필 2판 읽기(1판도 그대로)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 29 (C2): 줄 기록·공고 색인·점검 숫자 읽기(약속 C2)

**Files:**
- Modify: `frontend/types/lv-stat.ts`(끝에 줄 기록 타입)
- Create: `frontend/lib/server/lv-lines.ts`
- Create: `frontend/tests/lv-stat-lines-contract.spec.ts`(describe `line store`)
- Modify: `frontend/playwright.contract.config.ts`(`testMatch` 목록에 `"lv-stat-lines-contract.spec.ts"`)
- Modify: `frontend/tests/fixtures/lv-stat-v2.ts`

**Interfaces:**
- Consumes: Task C1의 `readJson`·`isRecord`·`isCount`·`isTime`·`isStrings`·`isOneOf`, `lvDataDir()`.
- Produces:
```ts
// frontend/types/lv-stat.ts
export type LvLineStatus = "mapped" | "excluded" | "undecided" | "failed";
export type LvLineRelation = "example" | "choose" | "all" | "none";
export type LvLineSource = "team" | "rule" | "llm";
export interface LvLineName { name: string; kind: string; category: string; relation: LvLineRelation }
export interface LvLineRecord {
  schema: "lv-stat-line/1"; lineKey: string; mapVersion: string; status: LvLineStatus; reason: "qsh" | "none" | null;
  categories: string[]; names: LvLineName[]; kinds: { kind: string; category: string }[];
  branches: { branch: string; category: string }[]; aiTool: boolean; source: LvLineSource; mappedAt: string;
  // Task A2가 쓰는 칸: 규칙 대체 답·못 정함·실패의 까닭(null | llm_off | no_key | …). 웹은 점수에 쓰지 않는다.
  cause: string | null;
}
export interface LvPostingIndex { schema: "lv-stat-postings/1"; updatedAt: string;
  postings: Record<string, { jobId: string; lineKeys: string[]; mappedAt: string }> }
// report.json의 llm과 byModel 칸마다 같은 일곱 칸이다(Task A7·A9가 씀). usd 말고는 0 이상 정수다.
// timeouts = 답이 없는 클라이언트 시간 초과 수, cacheWriteTokens·cacheReadTokens = 프롬프트 캐시 토큰 수.
export interface LvSpend { calls: number; timeouts: number; inputTokens: number; outputTokens: number;
  cacheWriteTokens: number; cacheReadTokens: number; usd: number }
export interface LvMappingReport {
  schema: "lv-stat-report/1"; updatedAt: string; postings: number; lines: number;
  listed: number; listComplete: boolean; postingsFailed: number; postingsPending: number;
  byStatus: { mapped: number; excluded_qsh: number; excluded_none: number; undecided: number; failed: number };
  bySource: { team: number; rule: number; llm: number }; byCategory: Record<LvCategoryCode, number>;
  byCause: Record<string, number>; topNames: [string, number][];
  llm: LvSpend & { capUsd: number; capReached: boolean; byModel: Record<string, LvSpend>; pendingLines: number; estimateUsd: number };
  run: { startedAt: string; finishedAt: string; complete: boolean };
}
// frontend/lib/server/lv-lines.ts ("server-only")
export function linesDir(): string;                                   // path.join(lvDataDir(), "lines")
export async function readLineRecord(lineKey: string): Promise<LvLineRecord | null>;
export async function readPostingIndex(): Promise<LvPostingIndex | null>;
export async function postingLines(jobId: string): Promise<{ status: "mapped" | "not_mapped_yet"; lines: number; records: LvLineRecord[] }>;
export async function readMappingReport(): Promise<LvMappingReport | null>;
```
  - fixture에 더한다:
    - `key(n: number): string` = `n.toString(16).padStart(64, "0")`.
    - `name(name, kind, category, relation = "all")`.
    - `line(n, fields?)`: 기본은 `mapped`, `reason: null`, 빈 배열, `aiTool: false`, `source: "rule"`, `cause: null`, `mapVersion: "2026-11-28.1/rules-1"`, `mappedAt: "2026-11-28T00:00:00.000Z"`.
    - `writeLines(dataDir: string, postings: Record<string, string[]>, records: LvLineRecord[]): Promise<void>`: 작업자처럼 `<dataDir>/lv-stat/lines/postings.json`과 `<dataDir>/lv-stat/lines/<lineKey>.json`을 쓴다(폴더 0700, 파일 0600). 색인 칸은 `jobId: "be:"+id`, `mappedAt` 고정이다.
    - `mappingReport(): LvMappingReport`(합성 값):
      - `updatedAt "2026-11-28T02:00:00Z"`, 공고 12, 줄 100, `listed` 13, `listComplete` true, `postingsFailed` 0, `postingsPending` 0. `run.complete`가 참이므로 상세 실패는 0이다(Task A9).
      - byStatus 60/10/20/7/3, bySource team 30·rule 20·llm 10, byCategory L12 O9 B30 E4 D15 F3 A6, topNames `[["Java",14],["Spring",11]]`.
      - byCause `{llm_off: 7, no_key: 0, no_sdk: 0, cap_reached: 0, key_rejected: 0, api_error: 2, bad_output: 1, refusal: 0}`.
      - llm `{calls 4, timeouts 0, inputTokens 12000, outputTokens 3000, cacheWriteTokens 0, cacheReadTokens 0, usd 0.0426, capUsd 10, capReached false, pendingLines 10, estimateUsd 0.031, byModel: {"claude-sonnet-5-5": {calls 3, timeouts 0, inputTokens 9000, outputTokens 2400, cacheWriteTokens 0, cacheReadTokens 0, usd 0.042}, "claude-haiku-5-5": {calls 1, timeouts 0, inputTokens 3000, outputTokens 600, cacheWriteTokens 0, cacheReadTokens 0, usd 0.0006}}}`. `timeouts`·`cacheWriteTokens`·`cacheReadTokens`는 `llm`과 `byModel` 칸마다 0이다.
      - run `{startedAt "2026-11-28T01:00:00Z", finishedAt "2026-11-28T02:00:00Z", complete true}`.

- [ ] **Step 1: 실패하는 시험**

  describe `line store`. beforeEach에서 임시 `CAREER_DATA_DIR`와 `captureErrors`를 준비하고, afterEach에서 되돌린다.
```ts
const notYet = { status: "not_mapped_yet", lines: 0, records: [] };
test("postingLines reads the mapped posting's records in index order", async () => {
  const kept = [line(1, { categories: ["B"] }), line(2, { status: "excluded", reason: "qsh" })];
  await writeLines(dataDir, { "9201": [key(1), key(2), key(3)] }, kept);       // key(3) 파일 없음
  expect(await lines.postingLines("be:9201")).toEqual({ status: "mapped", lines: 3, records: kept });
  expect(errors.calls).toEqual([]);
});
test("a record with a cause or an attempts count (rule fallback, LLM not used) is kept like any record", async () => {
  // attempts(약속 C2, Task A2가 씀)는 웹이 보지 않는다. 그 칸이 있어도 기록을 버리지 않는다.
  const fallback = { ...line(4, { categories: ["F"], cause: "no_key" }), attempts: 1 };
  const waiting = { ...line(5, { status: "undecided", cause: "llm_off" }), attempts: 0 };
  await writeLines(dataDir, { "9201": [key(4), key(5)] }, [fallback, waiting]);
  expect(await lines.postingLines("be:9201")).toEqual({ status: "mapped", lines: 2, records: [fallback, waiting] });
  expect(errors.calls).toEqual([]);
});
test("a posting missing from the index, a non-backend id, or no index is not mapped yet", async () => {
  expect(await lines.postingLines("be:9201")).toEqual(notYet);
  await writeLines(dataDir, { "9201": [key(1)] }, [line(1)]);
  for (const id of ["be:9202", "study-demo-backend", "be:0", "be:9201 "])
    expect(await lines.postingLines(id), id).toEqual(notYet);
});
test("broken or misnamed records are skipped and logged once as a count", async () => {
  await writeLines(dataDir, { "9201": [1, 2, 3, 4, 5, 6].map(key) }, [
    line(1), { ...line(2), status: "done" } as never, { ...line(4), cause: 7 } as never,
    { ...line(5), source: "haiku" } as never, { ...line(6), cause: undefined } as never]);   // cause 칸 없음
  await writeFile(path.join(dataDir, "lv-stat", "lines", `${key(3)}.json`), JSON.stringify(line(9)));   // 안의 lineKey가 다름
  expect((await lines.postingLines("be:9201")).records).toEqual([line(1)]);
  expect(errors.calls).toEqual([["LV line records ignored", { count: 5 }]]);
});
test("readLineRecord builds no path from a key that is not 64 lowercase hex", async () => {
  await writeLines(dataDir, {}, []);
  await writeFile(path.join(dataDir, "lv-stat", "decoy.json"), JSON.stringify(line(1)));
  for (const bad of ["../decoy", key(1).toUpperCase(), key(1).slice(1), `${key(1)}.json`])
    expect(await lines.readLineRecord(bad), bad).toBeNull();
});
test("an index that cannot be read throws; a half-written index is not mapped yet", async () => {
  const index = path.join(dataDir, "lv-stat", "lines", "postings.json");
  await mkdir(index, { recursive: true });
  await expect(lines.postingLines("be:9201")).rejects.toThrow();
  await rm(index, { recursive: true });
  await writeFile(index, '{"schema": "lv-stat-postings/1", "postings": {');
  expect(await lines.postingLines("be:9201")).toEqual(notYet);
});
test("readMappingReport keeps the C2 fields, drops the others, and rejects broken counts", async () => {
  const file = path.join(dataDir, "lv-stat", "lines", "report.json");
  await writeLines(dataDir, {}, []);
  const r = mappingReport(), haiku = r.llm.byModel["claude-haiku-5-5"];
  await writeFile(file, JSON.stringify({ ...r, note: "합성 메모", mapVersion: "2026-11-28.1/rules-1", unknownTeamNames: 2,
    llm: { ...r.llm, note: "x", byModel: { ...r.llm.byModel, "claude-haiku-5-5": { ...haiku, note: "x" } } },
    run: { ...r.run, note: "x" } }));
  expect(await lines.readMappingReport()).toEqual(r);
  const broken = [
    { ...r, byStatus: { ...r.byStatus, failed: -1 } },
    { ...r, bySource: { team: 30, rule: 20, haiku: 10 } },
    { ...r, byCause: { ...r.byCause, no_key: 1.5 } },
    { ...r, listComplete: 1 },
    { ...r, postingsPending: undefined },
    { ...r, run: { ...r.run, complete: "yes" } },
    { ...r, llm: { ...r.llm, estimateUsd: -1 } },
    { ...r, llm: { ...r.llm, cacheReadTokens: -1 } },
    { ...r, llm: { ...r.llm, byModel: { "claude-haiku-5-5": { ...haiku, usd: "0" } } } },
  ];
  for (const value of broken) {
    await writeFile(file, JSON.stringify(value));
    expect(await lines.readMappingReport()).toBeNull();
  }
  expect(errors.calls).toEqual(broken.map(() => ["LV mapping report ignored", { error: "ShapeMismatch" }]));
});
```
- [ ] **Step 2: 실행 → FAIL**
  - 명령: `npx playwright test --config=playwright.contract.config.ts tests/lv-stat-lines-contract.spec.ts -g "line store"`
  - 예상: beforeAll이 `Cannot find module '@/lib/server/lv-lines'`로 실패한다.
- [ ] **Step 3: 구현**
  - `readLineRecord`
    - 키가 `/^[0-9a-f]{64}$/`가 아니면 파일을 열지 않고 null이다.
    - 모양을 본다: schema, 안의 `lineKey`가 키와 같음, `status`·`reason`·`relation`·`source`(`team`·`rule`·`llm`)가 정한 값 중 하나, 배열 칸(원소 모양 포함), `aiTool` boolean, `mappedAt` 시각, `cause`는 null이거나 글(칸이 없으면 틀림).
    - 모양이 틀리면 null이다. `cause`가 있다고 버리지 않는다.
    - `attempts`(약속 C2)처럼 웹이 쓰지 않는 칸은 보지 않고, 그 칸 때문에 버리지 않는다.
  - `postingLines`
    - `jobId`가 `^be:[1-9]\d*$`가 아니면 파일을 읽지 않고 `not_mapped_yet`이다.
    - 색인 칸 `postings[id]`의 `jobId`가 같고, `lineKeys`가 64자 16진수 배열이어야 한다.
    - 키는 한 번씩, 색인 순서로 읽는다.
    - 버린 기록이 있으면 서버 기록 `LV line records ignored {count}` 한 줄을 남긴다.
  - 색인·점검 숫자 파일
    - 모양이 틀리면 null이고, 서버 기록 `LV posting index ignored`·`LV mapping report ignored {error: "ShapeMismatch"}`를 남긴다.
    - `readMappingReport`는 약속 C2 칸(Task A9가 더한 칸 포함)만 새 객체로 옮긴다. 안쪽 객체(`byStatus`·`bySource`·`llm`·`run`, `byModel`의 칸마다 `calls`·`timeouts`·`inputTokens`·`outputTokens`·`cacheWriteTokens`·`cacheReadTokens`·`usd`)도 정한 칸만 옮긴다. `llm`에도 같은 `LvSpend` 일곱 칸이 있다. `byCause`·`byModel`은 키를 모두 옮긴다(키 이름은 보지 않는다).
    - `timeouts`·`cacheWriteTokens`·`cacheReadTokens`는 버리지 않는다. Task D8이 Task C8 API로 `llm.cacheReadTokens > 0`인지와 `llm.timeouts`를 본다.
    - 수는 0 이상 정수다(`llm`과 `byModel` 칸마다의 `timeouts`·`cacheWriteTokens`·`cacheReadTokens` 포함, 칸이 없으면 틀림). 금액(`usd`·`estimateUsd`)은 0 이상 유한수, `capUsd`는 0보다 큰 수, `listComplete`·`capReached`·`run.complete`는 boolean, `updatedAt`·`run.startedAt`·`run.finishedAt`은 시각이다.
  - 파일이 없거나 반쯤 쓴 JSON이면 null이고, 그 밖의 읽기 오류는 던진다(`readJson`).
  - 서버 기록에 경로·글은 남기지 않는다.
- [ ] **Step 4: 실행 → PASS**
  - 같은 명령 → 7 passed. `npm run typecheck` PASS.
- [ ] **Step 5: commit**
  - `git add frontend/types/lv-stat.ts frontend/lib/server/lv-lines.ts frontend/tests/lv-stat-lines-contract.spec.ts frontend/tests/fixtures/lv-stat-v2.ts frontend/playwright.contract.config.ts`
  - `git commit -m "feat(frontend): LV 공고 줄 기록·색인·점검 숫자 읽기" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 30 (C3): 줄 점수와 축 값(약속 C4)

**Files:**
- Create: `frontend/lib/lv-stat/lines.ts`
- Modify: `frontend/types/posting-level.ts`
  - `SavedPostingLevel`에 `categoryValues?: Partial<Record<string, number | null>>`·`unknownCodes?: string[]`.
  - 새 `LvAxis`.
- Test: `frontend/tests/lv-stat-lines-contract.spec.ts`(describe `line score`)
- Docs: `lv-stat/service/CONTRACT.md` — `## 공고 문장 점수 (웹이 읽을 때 계산)` 절을 `## 공고 줄 점수 (2판, 웹이 읽을 때 계산)`으로 바꾼다.

**Interfaces:**
- Consumes: Task C1 `LvAnyProfile`·`LvProfileV2`·`LvCategoryV2`; Task C2 `LvLineRecord`.
- Produces:
```ts
// frontend/types/posting-level.ts
export interface LvAxis { score: number; lines: number; unknownLines: number }
// frontend/lib/lv-stat/lines.ts (순수, 서버·화면 공용)
export const lvScoredCodes: readonly LvCategoryCode[];               // ["L","O","B","E","D","F","A"]
export type LvLineValue = number | "unknown";                         // 0~5 또는 모름
export function lineCodes(record: LvLineRecord): LvCategoryCode[];    // mapped만: categories ∩ 7칸, 중복 없음, 기록 순서
export function lineValues(record: LvLineRecord, profile: LvAnyProfile): Partial<Record<LvCategoryCode, LvLineValue>>;
export function lineRow(record: LvLineRecord, profile: LvAnyProfile): SavedPostingLevel | null;
export function postingAxisCodes(records: LvLineRecord[]): LvCategoryCode[];   // lvScoredCodes 순서
export function postingAxes(records: LvLineRecord[], profile: LvAnyProfile):
  { axes: Partial<Record<LvCategoryCode, LvAxis>>; unknownAxes: Partial<Record<LvCategoryCode, number>> };
```

- [ ] **Step 1: 실패하는 시험**

  describe `line score`. `P = v2Profile()`, `V1 = v1Profile()`. 줄의 뜻은 주석에만 쓰고, 기대값은 fixture 값에서 손으로 셌다.
```ts
const R = {
  awsBackend: line(1, { categories: ["O", "B"], names: [name("AWS", "cloud", "O")] }),            // 'AWS 기반 백엔드 개발'
  javaSpring: line(2, { categories: ["L", "B"], names: [name("Java", "language", "L"), name("Java", "language", "B"),
                                                          name("Spring", "backend_framework", "B", "choose")] }),
  mysqlExample: line(3, { categories: ["D"], names: [name("MySQL", "rdbms", "D", "example")] }), // 'MySQL 등 관계형 DB'
  kafka: line(4, { categories: ["E"], names: [name("Kafka", "mq", "E")] }),
  aurora: line(5, { categories: ["D"], names: [name("Aurora", "rdbms", "D")] }),                // 진짜 정의에서도 잴 수 없는 rdbms 이름(Task A4 UNDETECTABLE)
  redis: line(6, { categories: ["D", "B"], names: [name("Redis", "nosql", "D"), name("Redis", "nosql", "B")] }),
  async: line(7, { categories: ["B"], branches: [{ branch: "async", category: "B" }] }),
  batch: line(8, { categories: ["B"], branches: [{ branch: "batch", category: "B" }] }),
  cloud: line(9, { categories: ["O"], kinds: [{ kind: "cloud", category: "O" }] }),
  aiTool: line(10, { categories: ["A"], aiTool: true }),
  frontend: line(11, { categories: ["F"] }),
  react: line(12, { categories: ["F"], names: [name("React", "frontend_framework", "F")] }),
  python: line(13, { categories: ["L"], names: [name("Python", "language", "L")] }),
  go: line(14, { categories: ["L"], names: [name("Go", "language", "L")] }),
  qsh: line(15, { status: "excluded", reason: "qsh" }),
  undecided: line(16, { status: "undecided", categories: ["B"] }),
  llm: line(17, { categories: ["A"], branches: [{ branch: "llm", category: "A" }] }),
  plainLWithQ: line(18, { categories: ["L", "Q"] }),
  fallback: line(19, { categories: ["B"], cause: "no_key" }),                                    // 규칙 대체 답으로 매핑된 줄
  nosqlKind: line(20, { categories: ["D"], kinds: [{ kind: "nosql", category: "D" }] }),
  auroraBackend: line(21, { categories: ["D", "B"], names: [name("Aurora", "rdbms", "D")] }),
  auroraExample: line(22, { categories: ["D"], names: [name("Aurora", "rdbms", "D", "example")] }), // 'Aurora 등 관계형 DB'
};
test("rule 2: a written name scores only by that name; other categories use rule 5", () => {
  expect(lineValues(R.awsBackend, P)).toEqual({ O: 1.0, B: 2.4 });
  expect(lineValues(R.javaSpring, P)).toEqual({ L: 2.5, B: 2.4 });
  expect(lineValues(R.python, P)).toEqual({ L: 3.5 });
  expect(lineValues(R.go, P)).toEqual({ L: 0 });
});
test("rule 4 example: the same kind also counts", () => expect(lineValues(R.mysqlExample, P)).toEqual({ D: 3.0 }));
test("rule 4 example: the kind is a candidate only when its byKind lv is a number (W4)", () => {
  expect(lineValues(R.auroraExample, P)).toEqual({ D: 3.0 });                       // Aurora는 모름, rdbms 3.0
  const nullKind = v2Profile(undefined, (x) => (x.categories.D.byKind = { rdbms: sub(null) }));
  const noKind = v2Profile(undefined, (x) => (x.categories.D.byKind = {}));
  expect(lineValues(R.auroraExample, nullKind)).toEqual({ D: "unknown" });          // 0이 되지 않는다
  expect(lineValues(R.auroraExample, noKind)).toEqual({ D: "unknown" });
});
test("a measurable name I did not use is 0", () => expect(lineValues(R.kafka, P)).toEqual({ E: 0 }));
test("a name the worker cannot measure is unknown, not 0 (Review Focus 2)", () =>
  expect(lineValues(R.aurora, P)).toEqual({ D: "unknown" }));
test("a name I used without a value is unknown", () => {
  expect(lineValues(R.redis, P)).toEqual({ D: "unknown", B: "unknown" });
  expect(lineValues(R.react, P)).toEqual({ F: "unknown" });
});
test("rules 3 and 6: kind and branch lines use only that evidence", () => {
  expect(lineValues(R.async, P)).toEqual({ B: 1.2 });
  expect(lineValues(R.batch, P)).toEqual({ B: 0 });
  expect(lineValues(R.cloud, P)).toEqual({ O: 1.0 });
  expect(lineValues(R.nosqlKind, P)).toEqual({ D: 0 });
  expect(lineValues(R.llm, P)).toEqual({ A: 1.0 });
});
test("until phase 2 is done, a missing branch or kind is unknown", () => {
  for (const phase2 of ["running", "cut", "skipped"] as const) {
    const p = v2Profile(undefined, (x) => (x.phase2 = phase2));
    expect(lineValues(R.batch, p), phase2).toEqual({ B: "unknown" });
    expect(lineValues(R.nosqlKind, p), phase2).toEqual({ D: "unknown" });
    expect(lineValues(R.async, p), phase2).toEqual({ B: 1.2 });
    expect(lineValues(R.kafka, p), phase2).toEqual({ E: 0 });
  }
});
test("W6: a branch entry with a null lv is unknown in every phase, never 0", () => {
  const both = line(23, { categories: ["B"], branches: [{ branch: "batch", category: "B" }, { branch: "async", category: "B" }] });
  for (const phase2 of ["done", "running", "cut", "skipped"] as const) {
    const p = v2Profile(undefined, (x) => { x.phase2 = phase2; x.categories.B.byBranch = { ...x.categories.B.byBranch, batch: sub(null) }; });
    expect(lineValues(R.batch, p), phase2).toEqual({ B: "unknown" });
    expect(lineValues(both, p), phase2).toEqual({ B: 1.2 });                // 모름이 아닌 후보(async 1.2)의 최댓값
  }
});
test("W6: a kind entry with a null lv is unknown in every phase, never 0", () => {
  for (const phase2 of ["done", "running", "cut", "skipped"] as const) {
    const p = v2Profile(undefined, (x) => { x.phase2 = phase2; x.categories.D.byKind = { ...x.categories.D.byKind, nosql: sub(null) }; });
    expect(lineValues(R.nosqlKind, p), phase2).toEqual({ D: "unknown" });
  }
});
test("rule 7: AI coding tool lines", () => {
  expect(lineValues(R.aiTool, P)).toEqual({ A: 0.5 });
  expect(lineValues(R.aiTool, v2Profile(undefined, (x) => (x.aiTool = { prStage: 3, trace: true })))).toEqual({ A: 3 });
  expect(lineValues(R.aiTool, v2Profile(undefined, (x) => (x.aiTool = { prStage: 0, trace: false })))).toEqual({ A: 0 });
});
test("rule 5: no name uses the highest LV of the category; a null category LV is unknown", () => {
  expect(lineValues(R.plainLWithQ, P)).toEqual({ L: 3.5 });
  expect(lineValues(R.frontend, P)).toEqual({ F: "unknown" });
});
test("only mapped lines are scored; a mapped line with a cause scores like any mapped line", () => {
  expect(lineValues(R.qsh, P)).toEqual({});
  expect(lineValues(R.undecided, P)).toEqual({});
  expect(lineValues(R.fallback, P)).toEqual({ B: 2.4 });
});
test("a v1 profile scores plain lines by the category LV; name, branch, kind and AI-tool lines are unknown (Review Focus 1)", () => {
  expect(lineValues(R.awsBackend, V1)).toEqual({ O: "unknown", B: 2.0 });
  expect(lineValues(R.javaSpring, V1)).toEqual({ L: "unknown", B: "unknown" });
  expect(lineValues(R.async, V1)).toEqual({ B: "unknown" });
  expect(lineValues(R.cloud, V1)).toEqual({ O: "unknown" });
  expect(lineValues(R.aiTool, V1)).toEqual({ A: "unknown" });
  expect(lineValues(R.plainLWithQ, V1)).toEqual({ L: 3.5 });
  expect(lineValues(R.frontend, V1)).toEqual({ F: "unknown" });
});
test("rows carry the line key, no text, the category values and the unknown codes", () => {
  expect(lineRow(R.awsBackend, P)).toEqual({ keywordId: key(1), text: "", categoryCodes: ["O", "B"], usedCodes: ["O", "B"],
    score: 34, referenceScore: null, referenceKind: null, evaluationKind: "CONFIRMED",
    evaluatedAt: "2026-11-28T01:00:00.000Z", categoryValues: { O: 20, B: 48 }, unknownCodes: [] });
  expect(lineRow(R.auroraBackend, P)).toMatchObject({ categoryCodes: ["D", "B"], usedCodes: ["B"], unknownCodes: ["D"], score: 48, categoryValues: { D: null, B: 48 } });
  expect(lineRow(R.redis, P)).toBeNull();
  expect(lineRow(R.aiTool, P)).toMatchObject({ score: 10, categoryValues: { A: 10 } });
});
test("axis values are the mean of known values × 20; unknown lines are counted; all-unknown categories stand apart", () => {
  const records = [R.awsBackend, R.javaSpring, R.mysqlExample, R.kafka, R.aurora, R.redis, R.async, R.batch, R.cloud,
                   R.aiTool, R.frontend, R.react, R.python, R.go, R.qsh, R.undecided, R.llm];
  expect(postingAxisCodes(records)).toEqual(["L", "O", "B", "E", "D", "F", "A"]);
  expect(postingAxes(records, P)).toEqual({
    axes: { L: { score: 40, lines: 3, unknownLines: 0 }, O: { score: 20, lines: 2, unknownLines: 0 },
            B: { score: 30, lines: 4, unknownLines: 1 }, E: { score: 0, lines: 1, unknownLines: 0 },
            D: { score: 60, lines: 1, unknownLines: 2 }, A: { score: 15, lines: 2, unknownLines: 0 } },
    unknownAxes: { F: 2 },
  });
});
test("an axis value rounds an exact half up and counts a line key once", () => {
  const L = (n: number, lang: string) => line(n, { categories: ["L"], names: [name(lang, "language", "L")] });
  expect(postingAxes([L(31, "Java"), L(32, "Go"), L(33, "Rust"), L(34, "Kotlin")], P).axes.L)
    .toEqual({ score: 13, lines: 4, unknownLines: 0 });                    // 25 × 2 ÷ 4 = 12.5
  expect(postingAxes([R.python, R.python], P).axes.L).toEqual({ score: 70, lines: 1, unknownLines: 0 });
});
```
- [ ] **Step 2: 실행 → FAIL**
  - 명령: `npx playwright test --config=playwright.contract.config.ts tests/lv-stat-lines-contract.spec.ts -g "line score"`
  - 예상: `Cannot find module '@/lib/lv-stat/lines'`.
- [ ] **Step 3: 구현** (시험이 정하지 못하는 판단만 적는다)
  - 규칙 차례는 약속 C4의 1~5번과 웹 보충 W1~W4·W6(CONTRACT ADDITIONS 3)이다. 위 시험이 그 경우를 모두 정한다.
  - 1판 프로필은 약속 C4 끝줄대로 한다: 그 카테고리의 이름·갈래·종류 줄과 A의 AI 도구 줄은 모름, 아니면 카테고리 `lv`(L은 `languages` 값도 후보).
  - 값은 0.1 단위 정수로 더한다(W5): `t = Math.round(v * 10)`.
    - 행: `categoryValues[c] = t × 2`, `score = Math.round(Σt × 2 / 쓴 수)`.
    - 축: `score = Math.round(Σt × 2 / 아는 줄 수)`. 1판 `scoreKeyword`와 같은 방식이라 정확한 .5는 올림된다.
  - 축은 `lineKey`가 같은 줄을 한 번만 센다.
  - 프로필의 맵(`byTech`·`byKind`·`byBranch`·`byLanguage`·`languages`)은 `Object.hasOwn`으로 찾는다(JSON 키가 `constructor` 같아도 안전하게).
  - CONTRACT.md `## 공고 문장 점수 (웹이 읽을 때 계산)` 절을 `## 공고 줄 점수 (2판, 웹이 읽을 때 계산)`으로 바꾼다.
    - 약속 C4의 1~5번 규칙과 축 값을 적는다.
    - 웹 보충 W1~W6을 적는다.
    - "1판 문장 점수(팀 문장, `lib/lv-stat/score.ts`)는 2판 공고 화면에서 쓰지 않는다. 그 파일은 정의 파일 재료(설계 5.1)라 지우지 않는다."를 적는다.
- [ ] **Step 4: 실행 → PASS**
  - 같은 명령 → 17 passed. `npm run typecheck` PASS.
- [ ] **Step 5: commit**
  - `git add frontend/lib/lv-stat/lines.ts frontend/types/posting-level.ts frontend/tests/lv-stat-lines-contract.spec.ts lv-stat/service/CONTRACT.md`
  - `git commit -m "feat(frontend): LV 공고 줄 점수와 축 값(2판 줄 규칙)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 31 (C4): 경쟁자 평균(서버)

**Files:**
- Create: `frontend/lib/server/lv-competitors.ts`
- Modify: `frontend/types/posting-level.ts`(새 `LvReference`)
- Modify: `frontend/tests/fixtures/lv-stat-v2.ts`: `writeProfile(dataDir: string, p: LvAnyProfile): Promise<string>`를 더한다. `<dataDir>/lv-stat/profiles/<sha256(namespace:subjectId) 앞 32자>.json`에 쓰고 그 경로를 돌려준다.
- Test: `frontend/tests/lv-stat-lines-contract.spec.ts`(describe `competitors`)

**Interfaces:**
- Consumes:
  - Task C1 `readProfile`.
  - Task C3 `postingAxes`·`postingAxisCodes`.
  - `db()`·SQLite 표 `saved_jobs`·`guests`·`users`(`lib/server/store.ts`).
  - `demoAccount`(`lib/server/demo-account.ts`), `profileNamespace()`(`lib/server/notices.ts`), `lvDataDir()`.
- Produces:
```ts
export interface LvReference { kind: "SAVED_MEMBERS"; count: number; axes: Partial<Record<LvCategoryCode, number>> }
export async function competitorReference(jobId: string, viewer: { subjectId: string; login: string },
  records: LvLineRecord[], now?: number): Promise<LvReference | null>;
```

- [ ] **Step 1: 실패하는 시험**

  준비(describe `competitors`):
  - beforeEach: 임시 `CAREER_DATA_DIR`, `CAREER_PROFILE_NAMESPACE=staging`, `captureErrors`.
  - SQLite 연결은 시험마다 새 폴더에서 연다: `globalThis.careerDb?.close()` 뒤 지운다. afterEach에서도 같다.
  - `realStore`는 beforeAll에서 불러온 진짜 `@/lib/server/store`다.
```ts
const viewer = { subjectId: "synthetic-subject", login: "synthetic-user" };
const posting = [line(101, { categories: ["B"] }), line(102, { categories: ["D"], names: [name("MySQL", "rdbms", "D", "example")] })];
const rival = (id: string, login: string, b: number, mysql: number | null, analyzedAt = "2026-11-28T00:00:00.000Z") =>
  v2Profile(id, (p) => { p.login = login; p.analyzedAt = analyzedAt;
    p.categories.B = { ...p.categories.B, lv: b, byTech: {}, byKind: {}, byBranch: {}, byLanguage: {} };
    p.categories.D = { ...p.categories.D, byTech: mysql === null ? {} : { MySQL: sub(mysql) }, byKind: {} }; });
const star = (id: string, jobId = "be:9401") => realStore.db().prepare("INSERT INTO saved_jobs VALUES(?,?,?,?)").run(id, jobId, "{}", 1);
async function three() { for (const [id, b, m] of [["c1", 2.0, 1.5], ["c2", 3.0, 2.0], ["c3", 2.5, 2.6]] as const) {
  await writeProfile(dataDir, rival(id, `synthetic-${id}`, b, m)); star(id); } }
const ask = (records = posting, now = 1_000_000) => competitors.competitorReference("be:9401", viewer, records, now);

test("three competitors give the integer average and the count only (Review Focus 5)", async () => {
  await three();
  const result = await ask();
  expect(result).toEqual({ kind: "SAVED_MEMBERS", count: 3, axes: { B: 50, D: 41 } });   // B 40·60·50, D 30·40·52
  expect(Object.keys(result!)).toEqual(["kind", "count", "axes"]);
});
test("fewer than three, or a posting without axes, gives null without a count (Review Focus 5)", async () => {
  await three();
  expect(await ask([line(103, { status: "excluded", reason: "qsh" })])).toBeNull();   // 축이 없다
  realStore.db().prepare("DELETE FROM saved_jobs WHERE user_id='c3'").run();
  expect(await ask()).toBeNull();
});
test("me, guests, the demo account and my GitHub login are not competitors", async () => {
  await three();
  for (const [id, login] of [["synthetic-subject", "synthetic-user"], ["c-guest", "synthetic-guest"], ["c-demo", "synthetic-demo"], ["c-twin", "Synthetic-User"]]) {
    await writeProfile(dataDir, rival(id, login, 5.0, 5.0)); star(id); }
  realStore.db().prepare("INSERT INTO guests VALUES(?)").run("c-guest");
  realStore.db().prepare("INSERT INTO users(id,email,name,password) VALUES(?,?,?,?)").run("c-demo", demoAccount.email, "데모", "x");
  expect(await ask()).toEqual({ kind: "SAVED_MEMBERS", count: 3, axes: { B: 50, D: 41 } });
});
test("only v2 profiles count (Review Focus 1)", async () => {
  await three(); await writeProfile(dataDir, v1Profile("c-old")); star("c-old");      // 1판 B 2.0 → 40, 들어가면 48
  expect(await ask([posting[0]])).toEqual({ kind: "SAVED_MEMBERS", count: 3, axes: { B: 50 } });
});
test("one per GitHub login, the latest analysis", async () => {
  await three(); await writeProfile(dataDir, rival("c-later", "SYNTHETIC-C1", 4.0, 3.5, "2026-11-28T05:00:00.000Z")); star("c-later");
  expect(await ask()).toEqual({ kind: "SAVED_MEMBERS", count: 3, axes: { B: 63, D: 54 } });
  await writeProfile(dataDir, rival("c-later", "SYNTHETIC-C1", 4.0, 3.5, "2026-11-27T00:00:00.000Z"));
  expect(await ask(posting, 2_000_000)).toEqual({ kind: "SAVED_MEMBERS", count: 3, axes: { B: 50, D: 41 } });
});
test("a competitor without a value on every axis does not count", async () => {
  await three(); realStore.db().prepare("DELETE FROM saved_jobs WHERE user_id='c3'").run();
  await writeProfile(dataDir, rival("c-partial", "synthetic-partial", 3.0, null)); star("c-partial");
  expect(await ask()).toBeNull();
});
test("the average is kept for 60 seconds", async () => {
  await three(); expect(await ask(posting, 1_000_000)).toMatchObject({ count: 3 });
  await rm(await writeProfile(dataDir, rival("c3", "synthetic-c3", 2.5, 2.6)));
  expect(await ask(posting, 1_059_999)).toMatchObject({ count: 3 });
  expect(await ask(posting, 1_060_000)).toBeNull();
});
test("a competitor profile that cannot be read is skipped and logged as a count only", async () => {
  await three(); const file = await writeProfile(dataDir, rival("c3", "synthetic-c3", 2.5, 2.6));
  await rm(file); await mkdir(file);
  expect(await ask()).toBeNull();
  expect(errors.calls).toEqual([["LV competitor profiles skipped", { count: 1 }]]);
});
test("an average rounds an exact half up", async () => {
  for (const [id, b] of [["h1", 2.0], ["h2", 2.0], ["h3", 2.0], ["h4", 2.1]] as const) {
    await writeProfile(dataDir, rival(id, `synthetic-${id}`, b, 1.0)); star(id); }
  expect(await ask([posting[0]])).toEqual({ kind: "SAVED_MEMBERS", count: 4, axes: { B: 41 } });   // 162 ÷ 4 = 40.5
});
```
- [ ] **Step 2: 실행 → FAIL**
  - 명령: `npx playwright test --config=playwright.contract.config.ts tests/lv-stat-lines-contract.spec.ts -g "competitors"`
  - 예상: `Cannot find module '@/lib/server/lv-competitors'`.
- [ ] **Step 3: 구현** (`import "server-only"`)
  - `postingAxisCodes(records)`가 비면(매핑 전, 뺀 줄뿐) 저장 회원을 읽지 않고 null이다.
  - 저장 회원은 SQL 한 번으로 고른다:

    `SELECT s.user_id AS id FROM saved_jobs s WHERE s.job_id=? AND NOT EXISTS (SELECT 1 FROM guests g WHERE g.user_id=s.user_id) AND NOT EXISTS (SELECT 1 FROM users u WHERE u.id=s.user_id AND u.email=?) ORDER BY s.user_id`

    인자는 `(jobId, demoAccount.email)`이다.
  - 사람마다 `readProfile`을 부른다.
    - 2판만 남긴다.
    - 그 사람의 `postingAxes(records, p).axes`를 점수만 담은 맵으로 바꾼다.
    - 읽다 던지면 그 사람은 빼고 센다. 빼낸 사람이 있으면 서버 기록 `LV competitor profiles skipped {count}` 한 줄을 남긴다.
  - 그 목록은 메모리(`globalThis.careerLvCompetitors`)에 둔다.
    - 키: `lvDataDir() + "\n" + profileNamespace() + "\n" + jobId`.
    - `now - at < 60_000`이면 다시 쓴다(`cacheMs` 「Claude 임시값」).
  - 요청마다 다음을 한다:
    - 나(`subjectId`)와 내 계정(대소문자 무시)을 뺀다.
    - 계정마다 `analyzedAt`이 가장 늦은 하나를 남긴다(같으면 먼저 읽은 것).
    - `postingAxisCodes(records)`의 모든 축에 값이 있는 사람만 센다.
    - `minCompetitors = 3`(사용자 결정)보다 적으면 null이다.
    - 축마다 `Math.round(합 / 인원)`.
  - 답에는 `kind`·`count`·`axes`만 둔다.
- [ ] **Step 4: 실행 → PASS**
  - 같은 명령 → 9 passed. `npm run typecheck` PASS.
- [ ] **Step 5: commit**
  - `git add frontend/lib/server/lv-competitors.ts frontend/types/posting-level.ts frontend/tests/fixtures/lv-stat-v2.ts frontend/tests/lv-stat-lines-contract.spec.ts`
  - `git commit -m "feat(frontend): ★한 회원 경쟁자 평균(3명 이상, 60초 캐시)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 32 (C5): my-levels를 우리 줄 기록으로(약속 C5)

**Files:**
- Modify: `frontend/lib/server/profile-levels.ts`(파일 전체를 다시 쓴다. `jobKeywords`·`scoreKeyword`·`KeywordsStatusError`를 뺀다)
- Modify: `frontend/app/api/jobs/my-levels/route.ts`(`GET`과 `loggedError`)
- Modify: `frontend/types/posting-level.ts`(`PostingLevels`)
- Test: `frontend/tests/lv-stat-contract.spec.ts`(describe `profile levels`)
- Docs: `frontend/docs/user-posting-levels.md`(끝에 '2026-11-28 2판' 절)

**Interfaces:**
- Consumes: Task C1 `readProfile`; Task C2 `postingLines`; Task C3 `lineRow`·`postingAxes`; Task C4 `competitorReference`·`LvReference`.
- Produces:
```ts
export async function profilePostingLevels(subject: string, jobId: string, version: string | null): Promise<PostingLevels | null>;
// PostingLevels에 더하는 칸(LV_STAT만): axes?: Partial<Record<LvCategoryCode, LvAxis>>;
//   unknownAxes?: Partial<Record<LvCategoryCode, number>>; reference?: LvReference | null;
//   mapping?: { status: "mapped" | "not_mapped_yet"; lines: number }; profileVersion?: 1 | 2; phase2?: LvPhase2 | null;
```
  - route `GET /api/jobs/my-levels?jobId=…[&version=…]`
    - 확인 순서: 401(비로그인·게스트) → 400(`jobId`가 없거나 200자 넘음, `version`이 있는데 비었거나 160자 넘음).
    - 그다음 스위치가 켜졌고 데모가 아니면 `profilePostingLevels`를 부른다. 답이 있으면 200.
    - 답이 없으면(프로필 없음 등) `version`이 없을 때 400 `공고와 분류 버전을 확인해 주세요.`, 있으면 지금처럼 `postingLevels`(RDS)다.
    - 오류는 지금처럼 502이고, 서버 기록에는 이름만 남긴다.

- [ ] **Step 1: 실패하는 시험**

  describe `profile levels`를 2판에 맞게 고친다.
  - 가짜 백엔드와 `requests`는 남긴다: LV_STAT 길이 백엔드를 부르지 않는지 본다.
  - `import { key, line, name, v2Profile, writeLines } from "./fixtures/lv-stat-v2"`.
  - describe의 `profileFile`·`store`는 `LvAnyProfile`을 받는다.
  - SQLite는 시험마다 새로 연다(Task C4와 같음). 진짜 `@/lib/server/store`를 beforeAll에서 `realStore`로 불러온다(route의 store만 가짜다).
  - 공고 9101: `writeLines(dataDir, { "9101": [key(1), key(2), key(3), key(4)] }, [line(1, { categories: ["B"] }), line(2, { categories: ["L","B"], names: [name("Java","language","L"), name("Java","language","B"), name("Spring","backend_framework","B","choose")] }), line(3, { categories: ["D"], names: [name("Aurora","rdbms","D")] }), line(4, { status: "excluded", reason: "qsh" })])`.
  - describe의 `row` 도우미를 2판 행으로 바꾼다: `const row = (n, codes, used, unknown, score, values) => ({ keywordId: key(n), text: "", categoryCodes: codes, usedCodes: used, score, referenceScore: null, referenceKind: null, evaluationKind: "CONFIRMED", evaluatedAt: "2026-11-28T01:00:00.000Z", categoryValues: values, unknownCodes: unknown })`.
```ts
const v2Body = (taxonomyVersion = version) => ({
  jobId: "be:9101", taxonomyVersion, source: "LV_STAT",
  levels: [row(1, ["B"], ["B"], [], 48, { B: 48 }), row(2, ["L", "B"], ["L", "B"], [], 49, { L: 50, B: 48 })],
  sources: [{ id: "lv-stat:synthetic-user", kind: "GITHUB", title: "synthetic-user", simulated: false }],
  labels: contractLabels, identityVerified: false, methodVersion: "lv-stat-s2-20261128",
  axes: { L: { score: 50, lines: 1, unknownLines: 0 }, B: { score: 48, lines: 2, unknownLines: 0 } },
  unknownAxes: { D: 1 }, reference: null, mapping: { status: "mapped", lines: 4 }, profileVersion: 2, phase2: "done",
});
test("rows, axes and mapping come from the line records, not the posting sentences", async () => {
  await store(v2Profile());
  expect(await profilePostingLevels(subject, "be:9101", version)).toEqual(v2Body());
  expect(requests).toEqual([]);
});
test("a v1 profile scores only plain lines and says it is v1 (Review Focus 1)", async () => {
  await store(analyzed());                                  // 1판 B 2.0
  expect(await profilePostingLevels(subject, "be:9101", version)).toMatchObject({
    levels: [{ ...row(1, ["B"], ["B"], [], 40, { B: 40 }), evaluatedAt: "2026-11-28T00:00:00+09:00" }],
    axes: { B: { score: 40, lines: 1, unknownLines: 1 } }, unknownAxes: { L: 1, D: 1 }, profileVersion: 1, phase2: null });
});
test("an unmapped posting answers not_mapped_yet with no rows", async () => {
  await store(v2Profile());
  expect(await profilePostingLevels(subject, "be:9999", version)).toMatchObject({
    levels: [], axes: {}, unknownAxes: {}, reference: null, mapping: { status: "not_mapped_yet", lines: 0 } });
});
test("the version is not used and is echoed as taxonomyVersion", async () => {
  await store(v2Profile());
  expect(await profilePostingLevels(subject, "be:9101", null)).toEqual(v2Body(""));
  expect(await profilePostingLevels(subject, "be:9101", "other-version")).toEqual(v2Body("other-version"));
});
test("no profile returns null without reading the line store", async () => {
  await mkdir(path.join(dataDir, "lv-stat", "lines", "postings.json"), { recursive: true });   // 읽으면 던진다
  expect(await profilePostingLevels(subject, "be:9101", version)).toBeNull();
});
test("an unreadable line store throws", async () => {
  await store(v2Profile()); await rm(path.join(dataDir, "lv-stat", "lines"), { recursive: true, force: true });
  await mkdir(path.join(dataDir, "lv-stat", "lines", "postings.json"), { recursive: true });
  await expect(profilePostingLevels(subject, "be:9101", version)).rejects.toThrow();
});
test("route answers with the competitor average and nothing about the competitors (Review Focus 5)", async () => {
  member(subject); await store(v2Profile());
  await writeLines(dataDir, { "9108": [key(81)] }, [line(81, { categories: ["B"] })]);
  for (const [id, b] of [["c1", 2.0], ["c2", 3.0], ["c3", 2.5]] as const) {
    await store(v2Profile(id, (p) => { p.login = `synthetic-${id}`; p.categories.B = { ...p.categories.B, lv: b, byTech: {}, byKind: {}, byBranch: {}, byLanguage: {} }; }));
    realStore.db().prepare("INSERT INTO saved_jobs VALUES(?,?,?,?)").run(id, "be:9108", "{}", 1); }
  const { status, body } = await myLevels("jobId=be:9108");
  expect(status).toBe(200);
  expect(body.reference).toEqual({ kind: "SAVED_MEMBERS", count: 3, axes: { B: 50 } });
  expect(body.axes).toEqual({ B: { score: 48, lines: 1, unknownLines: 0 } });
  for (const leak of ["c1", "c2", "c3", "synthetic-c1", "synthetic-c2", "synthetic-c3"])
    expect(JSON.stringify(body), leak).not.toContain(`"${leak}"`);
});
```
  - route 시험은 이렇게 고친다:
    - `route reads the profile before saved levels`: 2판 `store(v2Profile())` + RDS 연결 거부. 답 = `v2Body()`.
    - `route answers 502 when the line store cannot be read, and logs the error name only`: `postings.json`을 폴더로 둔다. 답 = `levelsFailure`, 서버 기록 = `[["My levels lookup failed", { jobId: "be:9101", error: "Error" }]]`. 이 시험이 `route answers 502 when the posting cannot be read`를 대신한다.
    - `route checks login and input before reading a profile`: 401 둘, `jobId` 없음 → 400, `version=`(빈 값) → 400. 프로필이 있으면 `jobId=be:9101`(버전 없음) → 200 `v2Body("")`. 프로필이 없으면 같은 요청 → 400 `공고와 분류 버전을 확인해 주세요.`.
  - 그대로 둔다(기대 본문만 2판): `route falls back to saved levels without a profile`, `route takes the saved-levels path when the staging switch is off, even with a profile`, `route reads only the session user's profile`, `route logs a profile it cannot read without the file path`, `route logs a saved-levels failure without the database address`, `route gives the demo account saved levels even with a profile`.
  - 위 새 시험이 대신하므로 지운다: `rows computed from profile`, `no profile returns null`, `labels and sources present`.
  - 2판에는 해당이 없어 지운다: `rows match page matching rule`, `version mismatch returns no rows`, `posting that cannot be read throws`, `keywords without text give no row`, `row names the categories that gave its score`.
- [ ] **Step 2: 실행 → FAIL**
  - 명령: `npx playwright test --config=playwright.contract.config.ts tests/lv-stat-contract.spec.ts -g "profile levels"`
  - 예상: `rows, axes and mapping come from the line records…`가 toEqual 차이로 실패한다(`axes` 없음, 행이 팀 문장에서 옴). `requests`에 skill-categories 주소가 있다.
- [ ] **Step 3: 구현**
  - `profilePostingLevels`
    - `readProfile` → 없으면 null.
    - 있으면 `postingLines(jobId)`를 읽는다.
    - 행 = 레코드마다 `lineRow`(null 뺌), `postingAxes`, `competitorReference(jobId, { subjectId: subject, login: profile.login }, records)`.
    - `taxonomyVersion: version ?? ""`, `profileVersion`·`phase2`(1판 null)를 채운다.
    - 나머지 칸(`sources`·`labels`·`identityVerified`·`methodVersion`)은 1판과 같다.
  - route는 위 순서대로 바꾸고, `loggedError`는 이름만 남긴다.
  - `user-posting-levels.md`에 '## 2026-11-28 스테이징 LV 서비스 2판(공고 줄 매핑)' 절을 더한다:
    - 줄 기록으로 답한다. `version`은 RDS 길에서만 쓴다.
    - 행·축·`unknownAxes`·`mapping`·`profileVersion`·`phase2`의 뜻.
    - 경쟁자 규칙: ★한 다른 회원, 나·게스트·데모·같은 계정 뺌, 2판만, 계정당 최근 하나, 모든 축 값, 3명 이상, 정수 평균, 60초, 축이 없으면 null.
    - 답에는 다른 회원의 id·계정·개별 값이 없다.
    - 1판 절의 "분류 버전이 없는 공고는 분석 결과…" 줄에 "2판에서 바뀜(아래)"을 붙인다.
- [ ] **Step 4: 실행 → PASS**
  - 같은 명령 → `profile levels` 전체 PASS.
  - `npm run test:api-contract` → 모두 PASS(1판 `score`·`store`·`job keywords`·`analysis api` 포함). `npm run typecheck` PASS.
- [ ] **Step 5: commit**
  - `git add frontend/lib/server/profile-levels.ts frontend/app/api/jobs/my-levels/route.ts frontend/types/posting-level.ts frontend/tests/lv-stat-contract.spec.ts frontend/docs/user-posting-levels.md`
  - `git commit -m "feat(frontend): 공고 LV를 우리 줄 기록으로 계산(my-levels 2판)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 33 (C6): 공고 화면 — 축 값·파란 선·모름

**Files:**
- Modify: `frontend/components/jobs/personal-job-comparison.tsx` — `PersonalJobComparison`의 읽기 effect(my-levels 묻기, `/api/lv-stat/analysis` 읽기, `sourceCount` 계산), `SavedLevelRadar`에 넘기는 값, 아래 안내 줄(`keywordError`·`levelError`·'분류된 역량 정보' 줄).
- Modify: `frontend/components/jobs/saved-level-radar.tsx` — `SavedLevelRadar`.
- Modify: `frontend/app/personal-comparison.css` — `.saved-level-labels` 규칙 다음에 `.saved-level-hint`·`.saved-level-unknown`(`.saved-level-labels`와 같은 글꼴).
- Test: `frontend/tests/lv-stat-analysis.spec.ts` — describe `analysis screen`의 공고 화면 시험(시험 `a posting scored from the analysis …`부터 describe 끝까지)과 도우미 `analyzedMemberOn`.
- Docs: `frontend/docs/user-posting-levels.md`(2판 절의 '공고 화면'), `lv-stat/service/CONTRACT.md` — `## 스테이징 스위치 (웹)`의 '꺼져 있으면' 줄 끝 문장, `## 사용자에게 보이는 글`.

**Interfaces:**
- Consumes: Task C5 `PostingLevels`(`axes`·`unknownAxes`·`reference`·`mapping`·`profileVersion`·`phase2`).
- Produces:
  - `SavedLevelRadar({ levels, labels, axes?, unknownAxes?, reference?, hints? }: { levels: SavedPostingLevel[]; labels?: string[]; axes?: PostingLevels["axes"]; unknownAxes?: PostingLevels["unknownAxes"]; reference?: LvReference | null; hints?: string[] })`.
  - `axes`가 없을 때(RDS·체험 화면)는 지금 동작 그대로다.
  - 화면 글(글자 그대로):
    - 범례 `경쟁자 평균(${count}명) · 본인 확인 안 됨`
    - 점 이름 `경쟁자 평균`
    - `경쟁자가 3명 이상이면 비교선이 보입니다`
    - `모름: <축 이름> n줄 · …`
    - `다시 분석하면 기술별 역량이 나옵니다`
    - `기술별 계산 중`
    - `이 공고의 요건 줄은 아직 매핑 전이에요.`

- [ ] **Step 1: 실패하는 시험**

  준비:
  - `analyzedMemberOn(page, sentences, reply = { status: 200, json: lvAnswer() }, version: string | null = examples.version)`를 `{ calls: { versions: (string|null)[]; analysisReads: number }, answer(reply) }`로 바꾼다. my-levels 요청마다 `searchParams.get("version")`을 모으고, `/api/lv-stat/analysis` 요청 수도 센다.
  - `lvAnswer(patch?)`는 2판 답을 만든다.
    - 행 점수는 일부러 축과 다르게 둔다. 축은 `axes`에서만 나와야 한다.
    - 값: L 행 score 90, `axes` L 40/3/0 · B 30/4/1 · D 60/1/2 · O 20/2/0, `unknownAxes {F: 2}`, `reference {kind: "SAVED_MEMBERS", count: 3, axes: {L: 50, B: 45, D: 41, O: 30, F: 20}}`, `mapping {mapped, 16}`, `profileVersion 2`, `phase2 "done"`.
```ts
test("the posting radar draws the answer's axes, the competitor line with its label, and the 모름 note", async ({ page }) => {
  const { calls } = await analyzedMemberOn(page, []);
  await page.goto(postingStats);
  const card = page.locator(".saved-level-radar"), radar = page.getByTestId("saved-level-radar");
  await expect(radar).toHaveAttribute("aria-label",
    "프로그래밍·CS 기초: 내 LV 40.0, 경쟁자 평균 LV 50.0. 백엔드 개발: 내 LV 30.0, 경쟁자 평균 LV 45.0, 모름 1줄. " +
    "데이터베이스: 내 LV 60.0, 경쟁자 평균 LV 41.0, 모름 2줄. 인프라·배포·운영: 내 LV 20.0, 경쟁자 평균 LV 30.0");
  for (const series of ["mine", "reference"])
    expect((await radar.locator(`polygon[data-series="${series}"]`).getAttribute("points"))!.split(" ")).toHaveLength(4);
  await expect(card.locator(".saved-level-legend")).toContainText("경쟁자 평균(3명) · 본인 확인 안 됨");
  await expect(card).toContainText("모름: 백엔드 개발 1줄 · 데이터베이스 2줄 · 프론트엔드·앱 개발 2줄");
  await expect(card).toContainText(labelLine);
  await expect(card).not.toContainText("(더미)");
  await expect(card).not.toContainText("경쟁자가 3명 이상이면 비교선이 보입니다");
  expect(calls.versions).toEqual([examples.version]);
});
test("without a competitor average the blue line is hidden and the 3-member note shows", async ({ page }) => {
  await analyzedMemberOn(page, [], { status: 200, json: lvAnswer({ reference: null }) });
  await page.goto(postingStats);
  const card = page.locator(".saved-level-radar"), radar = page.getByTestId("saved-level-radar");
  await expect(radar.locator('[data-series="reference"], [data-series-point="reference"]')).toHaveCount(0);
  await expect(card).toContainText("경쟁자가 3명 이상이면 비교선이 보입니다");
  await expect(card.locator(".saved-level-legend")).not.toContainText("경쟁자");
});
test("a v1 result shows the re-analyse hint and a result in phase 2 shows 기술별 계산 중 (Review Focus 1)", async ({ page }) => {
  const { answer } = await analyzedMemberOn(page, [], { status: 200, json: lvAnswer({ profileVersion: 1, phase2: null }) });
  await page.goto(postingStats);
  const card = page.locator(".saved-level-radar");
  await expect(card).toContainText("다시 분석하면 기술별 역량이 나옵니다");
  await expect(card).not.toContainText("기술별 계산 중");
  answer({ status: 200, json: lvAnswer({ phase2: "running" }) }); await page.reload();
  await expect(card).toContainText("기술별 계산 중");
  await expect(card).not.toContainText("다시 분석하면 기술별 역량이 나옵니다");
});
test("an unmapped posting shows the not-mapped note and the labels line, not the registration prompt", async ({ page }) => {
  await analyzedMemberOn(page, [], { status: 200, json: lvAnswer({ levels: [], axes: {}, unknownAxes: {}, reference: null, mapping: { status: "not_mapped_yet", lines: 0 } }) });
  await page.goto(postingStats);
  const card = page.locator(".saved-level-radar");
  for (const text of [emptyRadar, labelLine, "이 공고의 요건 줄은 아직 매핑 전이에요."]) await expect(card).toContainText(text);
  await expect(page.getByText(unclassified)).toHaveCount(0);
  await expect(page.getByText(unregistered)).toHaveCount(0);
});
test("a posting without a classification version asks my-levels without a version; an LV_STAT answer is the member's source and a 400 is not", async ({ page }) => {
  const { calls, answer } = await analyzedMemberOn(page, [], undefined, null);
  await page.goto(postingStats);
  await expect(page.getByTestId("saved-level-radar")).toBeVisible();
  expect(calls.versions).toEqual([null]);
  answer({ status: 400, json: { error: "공고와 분류 버전을 확인해 주세요." } }); await page.reload();
  await expect(page.getByRole("heading", { name: unregistered, exact: true })).toBeVisible();
  await expect(page.getByText("저장된 LV를 불러오지 못했습니다.")).toHaveCount(0);
  expect(calls.analysisReads).toBe(0);
});
```
  - 기존 시험은 2판 답으로 고친다:
    - `an analyzed member sees the empty chart with the labels line, not the registration prompt, when only Q, S or H sentences are on the posting` → 답 `axes {}`, `mapping {mapped, 3}`. 빈 차트·라벨이 보이고, 미등록·분류 안내·매핑 안내는 없다.
    - `an analysis that scores only two categories shows the numbers line and the labels line instead of a chart` → `axes` L 50/1/0 · B 40/1/0, `reference {count: 3, axes: {L: 55, B: 45}}`. card에 `프로그래밍·CS 기초 LV 50.0 (경쟁자 평균 55.0), 백엔드 개발 LV 40.0 (경쟁자 평균 45.0)`이 보이고 레이더는 없다.
  - 지운다(위 새 시험이 대신한다): `a posting scored from the analysis shows the labels line, no dummy mark or blue line, and puts each row only on its usedCodes axes`, `an analyzed member on a posting with no classified sentences sees the empty chart, the labels line and the not-yet-classified note`, `on a posting without a classification version, an analysis profile counts as the member's source; a 404 or no profile does not`.
- [ ] **Step 2: 실행 → FAIL**
  - 명령: `npx playwright test tests/lv-stat-analysis.spec.ts -g "posting|unmapped|classification version|Q, S or H|two categories"`
  - 예상: aria-label이 행 평균(L 90.0)으로 나오고, 범례·안내 글이 없다. 버전 없는 공고는 my-levels를 부르지 않는다(`versions` = `[]`).
- [ ] **Step 3: 구현**
  - 화면 흐름(`PersonalJobComparison`)
    - 회원이면 늘 my-levels를 묻는다. 공고 문장 답에 `version`이 있을 때만 `&version=`을 붙인다.
    - `source === "LV_STAT"`이면 행을 문장과 맞추지 않고 그 답을 그대로 `saved`에 둔다. RDS는 지금처럼 맞는 행만 둔다.
    - 실패 답: 503은 지금처럼 조용히 둔다. 버전 없이 물었는데 400이면 자료 없음이다. 그 밖은 `levelError`다.
    - `analysisSources`와 `/api/lv-stat/analysis` 읽기를 지운다.
    - 레이더에 `axes`·`unknownAxes`·`reference`와 `hints`를 넘긴다. `hints`는 `profileVersion === 1`, `phase2 === "running"`, `mapping.status === "not_mapped_yet"`일 때 위 글이다.
    - LV_STAT 답이면 `이 공고의 분류된 역량 정보가 아직 없습니다.`·`keywordError` 줄을 보이지 않는다.
  - 레이더(`SavedLevelRadar`)
    - `axes`가 있으면 축은 `visibleSkillCategories` 순서로 `axes`에 있는 코드만 그린다.
    - 축 값: `mine = axes[c].score`, `reference = reference?.axes[c] ?? null`, `unknownLines = axes[c].unknownLines`.
    - `hasReference = !!reference && 모든 축에 reference 값`. 이 길에서는 `labels`가 있어도 파란 선을 그린다.
    - aria 설명은 `, 경쟁자 평균 LV x.x`와 `, 모름 n줄`을 붙인다. 3축 미만은 숫자 줄에 ` (경쟁자 평균 x.x)`를 붙인다.
    - '모름' 줄은 축의 모름 줄(`unknownLines > 0`)과 `unknownAxes`를 합쳐 카테고리 순서로 한 줄에 둔다.
    - 빈 차트일 때도 라벨·모름·hints 줄을 보인다.
    - 다각형·점·눈금은 지금 코드를 그대로 쓴다.
  - 문서
    - user-posting-levels.md 2판 절에 '공고 화면' 항목을 더한다.
    - CONTRACT.md `## 스테이징 스위치 (웹)`의 '꺼져 있으면' 줄에서 "분류 버전이 없는 공고에서 프로필을 자료로 세지 않는다."를 "공고 화면은 분석 칸 GET을 읽지 않고, my-levels를 버전 없이도 묻는다(꺼져 있으면 RDS 길이라 버전 없는 물음은 400 → 자료 없음)."로 바꾼다.
    - CONTRACT.md `## 사용자에게 보이는 글`에 이 작업의 글을 더한다: 위 '화면 글' 7개, aria 설명에 붙는 `, 경쟁자 평균 LV x.x`·`, 모름 n줄`, 숫자 줄의 ` (경쟁자 평균 x.x)`.
- [ ] **Step 4: 실행 → PASS**
  - 같은 명령 → PASS.
  - `npx playwright test tests/lv-stat-analysis.spec.ts tests/job-category-comparison.spec.ts` PASS. RDS·체험 화면의 레이더는 그대로다.
  - `npm run typecheck`·`npm run lint` PASS.
- [ ] **Step 5: commit**
  - `git add frontend/components/jobs/personal-job-comparison.tsx frontend/components/jobs/saved-level-radar.tsx frontend/app/personal-comparison.css frontend/tests/lv-stat-analysis.spec.ts frontend/docs/user-posting-levels.md lv-stat/service/CONTRACT.md`
  - `git commit -m "feat(frontend): 공고 레이더에 줄 축 값·경쟁자 평균·모름 표시" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 34 (C7): 분석 칸 — 경쟁자 안내·2판 표시

**Files:**
- Modify: `frontend/components/analysis/github-lv-analysis.tsx`(Task D1이 먼저 고친 파일)
  - 상수(`extraReads` 옆), `State`, `received`, Task D1의 `isReading`, 읽기 `useEffect`, `send`.
  - `github-lv-guide` 다음의 안내 줄, 요약(`github-lv-labels` 다음).
- Modify: `frontend/app/analysis.css` — `.github-lv-guide` 규칙 다음에 `.github-lv-notice`, `.github-lv-labels` 규칙 다음에 `.github-lv-hint`.
- Test: `frontend/tests/lv-stat-analysis.spec.ts`(describe `analysis screen`)
  - import에 `LvAnyProfile`·`LvPhase2`와 `./fixtures/lv-stat-v2`의 `v2Profile`.
  - 도우미 `reading`의 profile 형을 `LvAnyProfile | null`로 넓힌다.
  - 새 도우미 `inPhase2`·`inPhase2Wait`, 시험 8개.
- Docs: `lv-stat/service/CONTRACT.md` — `## jobs/<jobId>.json`의 '읽는 차례' 줄과 데모 계정 줄, `## 사용자에게 보이는 글`.

**Interfaces:**
- Consumes: Task C1 `LvAnyProfile`·`LvProfileV2`·`LvPhase2`, fixture `v2Profile`; Task D1 `isReading`·`received`(더 읽는 3번 규칙)·`waitEnders`(401·404).
- Produces: 화면 글과 읽기 간격(뒤 작업은 쓰지 않음).
  - 글: `★한 공고의 경쟁자 평균에 이름 없이 들어갑니다(3명 이상일 때)`(새), `다시 분석하면 기술별 역량이 나옵니다`·`기술별 계산 중`(Task C6과 같은 글).
  - 「Claude 임시값」 `phase2PollMs = 30000`, `phase2Reads = 24`(2단계 상한 10분 + 2분 여유).

- [ ] **Step 1: 실패하는 시험**
```ts
const notice = "★한 공고의 경쟁자 평균에 이름 없이 들어갑니다(3명 이상일 때)";
test("the block says starred postings use the result without names, for visitors and members", async ({ page }) => {
  await account(page, false); const api = await analysisApi(page);
  api.answerGet({ status: 401, json: { error: "로그인이 필요합니다." } });
  await page.goto("/analysis");
  await expect(page.getByRole("region", { name: title })).toContainText(notice);
  api.answerGet({ status: 200, json: { job: null, profile: null } }); await page.reload();
  await expect(page.getByRole("region", { name: title })).toContainText(notice);
});
test("a v1 result shows the re-analyse hint under the summary (Review Focus 1)", async ({ page }) => {
  await account(page, true); const api = await analysisApi(page);
  api.answerGet(reading({ status: "done", stage: "끝" }, syntheticProfile("screen-member", screenJobId)));
  await page.goto("/analysis");
  const block = page.getByRole("region", { name: title });
  await expect(block.getByRole("listitem")).toHaveText(summary);
  await expect(block).toContainText("다시 분석하면 기술별 역량이 나옵니다");
  await expect(block).not.toContainText("기술별 계산 중");
});
const inPhase2 = (phase2: LvPhase2) => v2Profile("screen-member", (p) => { p.jobId = screenJobId; p.phase2 = phase2; });
// 분석을 요청하고, 다음 읽기에서 끝난 요청과 아직 2단계(phase2 running)인 2판 결과를 받는다.
// 시계는 걸린 읽기가 없을 때 멈춘다(pauseAt이 걸린 타이머를 한 번 쏘지 않게).
async function inPhase2Wait(page: Page) {
  await account(page, true); const api = await analysisApi(page);
  await page.clock.install({ time: loaded }); await page.goto("/analysis");
  const block = page.getByRole("region", { name: title });
  const start = block.getByRole("button", { name: "분석 시작", exact: true });
  await block.getByPlaceholder("https://github.com/아이디").fill(address);
  await expect(start).toBeEnabled();
  await page.clock.pauseAt(paused);
  const before = api.calls.get;
  await start.click();
  await expect(block.getByRole("status")).toHaveText("대기");
  api.answerGet(reading({ status: "done", stage: "끝" }, inPhase2("running")));
  await page.clock.runFor(5000); await expect.poll(() => api.calls.get).toBe(before + 1);
  await expect(block).toContainText("기술별 계산 중");
  return { api, block, first: before + 1 };
}
test("a result still in phase 2 shows its summary with 기술별 계산 중 and reads every 30 seconds until phase 2 is done", async ({ page }) => {
  const { api, block, first } = await inPhase2Wait(page);
  await expect(block.getByRole("listitem")).toHaveCount(7);            // 2판 결과도 읽는다
  await expect(block.getByRole("alert")).toHaveCount(0);
  await page.clock.runFor(29900); await settle(page); expect(api.calls.get).toBe(first);
  api.answerGet(reading({ status: "done", stage: "끝" }, inPhase2("done")));
  await page.clock.runFor(100); await expect.poll(() => api.calls.get).toBe(first + 1);
  await expect(block).not.toContainText("기술별 계산 중");
  await page.clock.runFor(60000); await settle(page); expect(api.calls.get).toBe(first + 1);
});
test("phase 2 that never ends stops reading after 24 more reads", async ({ page }) => {
  const { api, first } = await inPhase2Wait(page);
  for (let count = 1; count <= 24; count++) {
    await page.clock.runFor(30000); await expect.poll(() => api.calls.get).toBe(first + count); await settle(page); }
  await page.clock.runFor(120000); await settle(page); expect(api.calls.get).toBe(first + 24);
});
for (const { answer, what, error } of [
  { answer: { status: 500, json: { error: "합성 서버 오류" } } as Answer, what: "a 500", error: "합성 서버 오류" },
  { answer: "lost" as Answer, what: "a lost connection", error: "연결을 확인해 주세요." },
]) {
  test(`during the phase-2 wait, ${what} counts as one of the 24 reads: its error shows, the result stays and reading goes on`, async ({ page }) => {
    const { api, block, first } = await inPhase2Wait(page);
    api.answerGet(answer);
    await page.clock.runFor(30000); await expect.poll(() => api.calls.get).toBe(first + 1);
    await expect(block.getByRole("alert")).toHaveText(error);
    await expect(block).toContainText("기술별 계산 중");
    await expect(block.getByRole("listitem")).toHaveCount(7);
    for (let count = 2; count <= 24; count++) {
      await page.clock.runFor(30000); await expect.poll(() => api.calls.get).toBe(first + count); await settle(page); }
    await page.clock.runFor(120000); await settle(page); expect(api.calls.get).toBe(first + 24);
  });
}
// Task D1이 남긴 waitEnders(401·404)만 2단계 기다림도 바로 끝낸다.
for (const { answer, what, then, check } of waitEnders) {
  test(`during the phase-2 wait, ${what} ends the wait: the block ${then} and reading stops`, async ({ page }) => {
    const { api, block, first } = await inPhase2Wait(page);
    api.answerGet(answer);
    await page.clock.runFor(30000); await expect.poll(() => api.calls.get).toBe(first + 1); await settle(page);
    await page.clock.runFor(120000); await settle(page); expect(api.calls.get).toBe(first + 1);
    await check(page, block);
    await expect(block.getByRole("listitem")).toHaveCount(0);
  });
}
```
  - 기존 시험도 그대로 통과해야 한다:
    - 요약 `listitem` 7개.
    - `getByRole("status")`가 하나뿐이다. 새 줄은 `<p>`이고 role이 없다.
    - 휴대폰 폭·axe 시험(1판 결과라 안내 줄이 보이는 채로).
    - Task D1의 기다림 시험(더 읽는 3번, 401·404).
- [ ] **Step 2: 실행 → FAIL**
  - 명령: `npx playwright test tests/lv-stat-analysis.spec.ts -g "starred|re-analyse|phase 2|phase-2"`
  - 예상: 안내 글이 없다. 30초 뒤 읽기가 없다(`first + 1` 기다림이 시간을 넘김).
- [ ] **Step 3: 구현**
  - 안내 한 줄 `<p className="github-lv-notice">`를 `github-lv-guide` 다음에 늘 둔다.
  - 요약의 라벨 줄(`github-lv-labels`) 뒤에 `<p className="github-lv-hint">`를 둔다: 1판이면 '다시 분석…', 2판이고 `phase2 === "running"`이면 '기술별 계산 중'.
  - 타입: `State.profile`과 Task D1의 `isReading`을 `LvAnyProfile`로 넓힌다(`body is { job: LvJob | null; profile: LvAnyProfile | null }`). 프로필 schema를 본다면 `/1`·`/2`를 모두 받는다.
  - `State.computing`(2단계를 기다리며 읽은 수, 0이면 기다리지 않음)은 `received`·`send`가 정한다:
    - 맞는 200: 요청이 done이고, 그 요청의 결과이고(stale 아님), 2판 `phase2 === "running"`이면 `computing + 1`, 아니면 0.
    - 401·404: 0(Task D1처럼 바로 끝낸다).
    - 그 밖의 200이 아닌 답·모양이 다른 200·끊김: `computing > 0`이면 `computing + 1`이고 요청·결과는 그대로 둔다. 글은 Task D1대로 `readError`다. D1의 더 읽는 3번과 같은 규칙이다.
    - POST(202·401): 0.
  - 읽기 effect: 첫 읽기, `running || settling`(간격 `pollMs`), 또는 `0 < computing <= phase2Reads`(간격 `phase2PollMs`)일 때만 다음 읽기를 잡는다.
  - CONTRACT.md
    - `## jobs/<jobId>.json`의 '읽는 차례' 줄 끝에 더한다: "2판 결과가 `phase2: \"running\"`이면 요청이 `done`이어도 30초마다 다시 읽는다(최대 24번, 「Claude 임시값」 2단계 상한 10분 + 2분). 그사이 401·404만 기다림을 끝내고, 그 밖의 200이 아닌 답·모양이 다른 200·연결 끊김은 24번 중 한 번으로 세고 그 글을 보인다(결과와 '기술별 계산 중'은 그대로)."
    - 같은 절의 데모 계정 줄('「제안」: 결과는 넣은 사람에게만 보인다') 뒤에 더한다: "2판부터 그 사람이 ★한 공고의 경쟁자 평균에는 이름 없이 들어간다(3명 이상일 때, 사용자 결정 2026-11-28). 분석 칸이 이를 한 줄로 알린다." 이 문장은 이 작업만 쓴다.
    - `## 사용자에게 보이는 글`에 안내 줄 글을 더한다. `다시 분석하면 기술별 역량이 나옵니다`·`기술별 계산 중`은 Task C6이 넣었다(없으면 넣는다).
- [ ] **Step 4: 실행 → PASS**
  - `npx playwright test tests/lv-stat-analysis.spec.ts -g "analysis screen"` 전체 PASS. `npm run typecheck`·`npm run lint` PASS.
- [ ] **Step 5: commit**
  - `git add frontend/components/analysis/github-lv-analysis.tsx frontend/app/analysis.css frontend/tests/lv-stat-analysis.spec.ts lv-stat/service/CONTRACT.md`
  - `git commit -m "feat(frontend): 분석 칸에 경쟁자 안내·기술별 계산 표시" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 35 (C8): 매핑 점검 숫자 API(로그인한 회원)

**Files:**
- Create: `frontend/app/api/lv-stat/mapping/route.ts`
- Test: `frontend/tests/lv-stat-lines-contract.spec.ts`(describe `mapping api`)
- Docs: `lv-stat/service/CONTRACT.md` — `## 스테이징 스위치 (웹)`의 '꺼져 있으면' 줄, 그 절 다음의 새 절 `## 매핑 점검 (웹)`, `## 사용자에게 보이는 글`.

**Interfaces:**
- Consumes: Task C2 `readMappingReport`·`LvMappingReport`; `user`·`isGuest`(store.ts), `lvStatEnabled`.
- Produces: `GET /api/lv-stat/mapping`, `export const runtime = "nodejs"`, 헤더 `Cache-Control: private, no-store`.
  - 404 `GitHub 분석을 쓸 수 없어요.`(스위치 꺼짐, 세션 전)
  - 401 `로그인이 필요합니다.`(비로그인·게스트)
  - 200 `{ report: LvMappingReport | null }`(데모 계정도 읽음, 숫자뿐). 칸은 약속 C2(Task A9가 더한 칸 포함) 그대로다. `llm`과 `byModel` 칸마다의 `timeouts`·`cacheWriteTokens`·`cacheReadTokens`도 옮긴다(Task D8이 읽음).
  - 500 `매핑 점검 숫자를 불러오지 못했어요.`(서버 기록 `LV mapping report failed {error: 이름}`)

- [ ] **Step 1: 실패하는 시험**
  - route의 `@/lib/server/store`를 가짜 `.cjs`로 바꾼다. 가짜는 `user`·`isGuest`가 부름을 `calls`에 남긴다.
  - `reportFile()` = `<dataDir>/lv-stat/lines/report.json`.
```ts
test("with the switch off it is 404 before the session is read", async () => {
  process.env.CAREER_LV_STAT = "off"; member("member-a");
  expect(await get()).toEqual({ status: 404, cacheControl: "private, no-store", body: { error: "GitHub 분석을 쓸 수 없어요." } });
  expect(calls).toEqual([]);
});
test("signed-out visitors and guests get 401", async () => { /* as(null) → 401, guest → 401 */ });
test("a member gets the counts; without a report it is null", async () => {
  member("member-a");
  expect(await get()).toEqual({ status: 200, cacheControl: "private, no-store", body: { report: null } });
  await writeLines(dataDir, {}, []);
  await writeFile(reportFile(), JSON.stringify({ ...mappingReport(), note: "합성 메모" }));
  expect(await get()).toEqual({ status: 200, cacheControl: "private, no-store", body: { report: mappingReport() } });
});
test("detail failures, remaining postings, the run and counts by cause come through as written (Review Focus 3)", async () => {
  member("member-a");
  const r = mappingReport();
  const partial = { ...r, listComplete: false, postingsFailed: 5, postingsPending: 3,
    byCause: { ...r.byCause, api_error: 4 }, run: { ...r.run, complete: false } };
  await writeLines(dataDir, {}, []); await writeFile(reportFile(), JSON.stringify(partial));
  expect((await get()).body).toEqual({ report: partial });
});
test("the LLM cap, the pending lines and their estimate come through as written (Review Focus 4)", async () => {
  member("member-a");
  const r = mappingReport();
  const capped = { ...r, byStatus: { ...r.byStatus, undecided: 40 }, byCause: { ...r.byCause, cap_reached: 33 },
    llm: { ...r.llm, usd: 10, capReached: true, pendingLines: 43, estimateUsd: 0.2 } };
  await writeLines(dataDir, {}, []); await writeFile(reportFile(), JSON.stringify(capped));
  expect((await get()).body).toEqual({ report: capped });
});
test("the demo account may read the counts", async () => { /* demo → 200 */ });
test("an unreadable report is 500 and the log has the error name only", async () => {
  member("member-a"); await mkdir(reportFile(), { recursive: true });
  expect(await get()).toEqual({ status: 500, cacheControl: "private, no-store", body: { error: "매핑 점검 숫자를 불러오지 못했어요." } });
  expect(errors.calls).toEqual([["LV mapping report failed", { error: "Error" }]]);
});
```
- [ ] **Step 2: 실행 → FAIL**
  - 명령: `npx playwright test --config=playwright.contract.config.ts tests/lv-stat-lines-contract.spec.ts -g "mapping api"`
  - 예상: `Cannot find module '@/app/api/lv-stat/mapping/route'`.
- [ ] **Step 3: 구현**
  - 분석 route(`app/api/lv-stat/analysis/route.ts`)와 같은 꼴: `reply`·`refuse`·`unexpected`.
  - CONTRACT.md
    - `## 스테이징 스위치 (웹)`의 '꺼져 있으면' 줄에 "`GET /api/lv-stat/mapping`·`/api/lv-stat/mapping/lines`는 세션을 읽기 전에 404"를 더한다.
    - 그 절 다음에 새 절 `## 매핑 점검 (웹)`을 둔다: 숫자 API(로그인한 회원·데모 계정이 읽음), 답 `{report}`, 칸은 약속 C2(`llm`·`byModel`·`pendingLines`·`estimateUsd`, `listed`·`listComplete`·`postingsFailed`·`postingsPending`·`byCause`·`run` 포함)만 옮긴다. `llm`과 `byModel`의 칸마다 `calls`·`timeouts`·`inputTokens`·`outputTokens`·`cacheWriteTokens`·`cacheReadTokens`·`usd`를 옮긴다(Task D8이 이 API로 `llm.cacheReadTokens > 0`인지와 `llm.timeouts`를 본다).
    - `## 사용자에게 보이는 글`에 `매핑 점검 숫자를 불러오지 못했어요.`를 더한다.
- [ ] **Step 4: 실행 → PASS**
  - 같은 명령 → 7 passed. `npm run typecheck` PASS.
- [ ] **Step 5: commit**
  - `git add frontend/app/api/lv-stat/mapping/route.ts frontend/tests/lv-stat-lines-contract.spec.ts lv-stat/service/CONTRACT.md`
  - `git commit -m "feat(frontend): 공고 줄 매핑 점검 숫자 API" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 36 (C9): 관리자 전용 매핑 줄 목록 API(줄 글은 그때 읽음)

**Files:**
- Create: `frontend/lib/server/lv-mapping.ts`, `frontend/app/api/lv-stat/mapping/lines/route.ts`
- Modify: `frontend/types/lv-stat.ts`(목록 타입)
- Test: `frontend/tests/lv-stat-lines-contract.spec.ts`(describe `line key`, `mapping lines api`)
- Docs: `lv-stat/service/CONTRACT.md` — `## 매핑 점검 (웹)` 절, `## 사용자에게 보이는 글`.

**Interfaces:**
- Consumes:
  - Task C2 `readPostingIndex`·`readLineRecord`·`LvLineSource`.
  - `backendUrl()`(`lib/server/backend-jobs.ts`), `memberRole()`(`lib/server/notices.ts`), `user`·`isGuest`, `lvStatEnabled`.
- Produces:
```ts
export type LvLineListStatus = "excluded_none" | "undecided" | "failed";
export interface LvMappingLines { status: LvLineListStatus; total: number; offset: number;
  items: { lineKey: string; source: LvLineSource; postingCount: number;
           postings: { jobId: string; href: string }[]; text: string | null }[] }
export function lineKey(text: string): string | null;                // Task A2 line_key와 같음, 빈 글이면 null
export async function mappingLines(status: LvLineListStatus, offset: number): Promise<LvMappingLines>;
// GET /api/lv-stat/mapping/lines?status=excluded_none|undecided|failed&offset=0..100000
// 404(꺼짐, 세션 전) · 401 · 403 "관리자만 접근할 수 있습니다." · 400 "조회 조건을 확인해 주세요."
// · 200 LvMappingLines · 500 "매핑 줄 목록을 불러오지 못했어요."
```

- [ ] **Step 1: 실패하는 시험**
```ts
test.describe("line key", () => {
  // Task A2 `VECTORS`(= Task A9가 CONTRACT.md `## 공고 줄 기록 (lines/)`에 적는 표)와 같은 19행, 같은 차례다. 행을 더하거나 빼지 않는다.
  // 특수 글자는 `\u{…}`·`\xHH` 이스케이프로만 쓴다(날 글자 금지). 제어 글자도 `\x85`·`\x1f`·`\x01`로 쓴다.
  const K1 = "50a54246292e40ad9fca77c2d7748134717ce14f6f1003227c15260b2c8abbec";    // "Java 기반 백엔드 개발 경험"
  const K2 = "8e31ace2b569f18190366142dccff1840545faa2429612b6bd7e3ef9ee4684fd";    // "자바 개발 경험"
  const KD = "d8218eaac94dee969a01d960cdc353781257a1b7d5af9d992cf49f43bb6ecc35";    // "Java / Spring 경험"
  const KAB = "c8687a08aa5d6ed2044328fa6a697ab8e96dc34291e8c2034ae8c38e6fcc6d65";   // "a b"
  const KJ = "c1ba60ce13586503a21a05e9ef0bb959f1ba74a1d37bcfcbf5fc6bfb548f684d";    // "Java"
  const VECTORS: [string, string | null][] = [
    ["Java 기반 백엔드 개발 경험", K1], ["  Java\t기반 백엔드\n\n개발\u{3000}경험 ", K1],
    ["자바 개발 경험", K2], ["자바 개발 경험".normalize("NFD"), K2],
    [" Java\u{3000}/\t Spring\n경험 ", KD], ["Java / Spring 경험".normalize("NFD"), KD],
    ["a b", KAB], ["a\x85b", KAB], ["a\xa0b", KAB], ["a\u{2028}b", KAB],
    ["a\x1fb", "f04cdced9736a69da6103f08a4daaf8c485dd481217d218a1b4993c8c3968e13"],   // U+001F는 White_Space가 아님
    ["\x01Java", KJ], ["Java", KJ], ["\xa0Java\u{2028}", KJ],                          // 앞뒤 U+0000–U+0020은 지움
    ["a\u{feff}b", "47a12dcb64e9ad8dc2c0819464d72388679ea0da7811edea2acedaf2f13deda7"],   // U+FEFF는 공백이 아님
    ["a\u{200b}b", "8df62aef5f92e4c30c0c938497f55f60078c361a476e7e0448485194ad79f884"],   // U+200B는 공백이 아님
    ["\u{200b}React 경험", "58c557147857973b807b0aac302d55f6eb95fad17dd21d18dcf5317207e595d4"],
    ["React 경험", "842ad8714f9b2f40e34a9830fe83eca54f6ff7d85fd202e0746f82489b6e0d89"],
    [" \t\n", null],
  ];
  test("matches the worker and the backend fingerprint: NFC, Unicode White_Space runs, U+0000-U+0020 trimmed, sha256 hex", () => {
    for (const [text, want] of VECTORS) expect(lineKey(text), JSON.stringify(text)).toBe(want);
  });
});
```
  describe `mapping lines api` 준비:
  - 가짜 백엔드 `GET /api/postings/{id}`가 상세 모양(`analysis.recruitUnits[].items[]{itemId, category, seq, text, quote, requirements}`)을 준다.
    - 9301: 필수 `합성 줄 하나`, 우대 `합성 줄 둘`, 업무 `합성 업무 줄`.
    - 9302: 우대 `합성 줄 하나`, 필수 `합성 줄 셋`.
    - 9303: 500. 9304: 답하지 않음.
  - `const k = (t: string) => createHash("sha256").update(t).digest("hex")`(시험 글은 이미 정리된 글).
  - 색인: `{"9301": [k("합성 줄 하나"), k("합성 줄 둘")], "9302": [k("합성 줄 하나"), k("합성 줄 셋")]}`.
  - 기록: 하나는 excluded/none·llm, 둘은 undecided·rule, 셋은 excluded/none·rule.
  - route의 store·notices를 가짜로 바꾸고, `admins = ["admin-a"]`로 둔다.
  - 도우미 `filesUnder(dir)`(재귀 readdir)를 이 describe에 둔다.
```ts
const href = (id: number) => `/jobs?job=be%3A${id}&view=posting`;
test("an admin lists 카테고리 변수에 해당하지 못함 lines with posting links and the live text", async () => {
  member("admin-a");
  expect((await get("status=excluded_none")).body).toEqual({ status: "excluded_none", total: 2, offset: 0, items: [
    { lineKey: k("합성 줄 하나"), source: "llm", postingCount: 2,
      postings: [{ jobId: "be:9301", href: href(9301) }, { jobId: "be:9302", href: href(9302) }], text: "합성 줄 하나" },
    { lineKey: k("합성 줄 셋"), source: "rule", postingCount: 1, postings: [{ jobId: "be:9302", href: href(9302) }], text: "합성 줄 셋" }] });
  expect(requests).toEqual(["/api/postings/9301", "/api/postings/9302"]);
  expect((await get("status=undecided")).body.items.map((i: { text: string }) => i.text)).toEqual(["합성 줄 둘"]);
  expect((await get("status=failed")).body).toEqual({ status: "failed", total: 0, offset: 0, items: [] });
});
test("line text is fetched each time and is never written to disk or logs", async () => {
  member("admin-a"); await get("status=excluded_none"); await get("status=excluded_none");
  expect(requests).toHaveLength(4);
  for (const file of await filesUnder(dataDir)) expect(await readFile(file, "utf8"), file).not.toContain("합성 줄");
  expect(JSON.stringify(errors.calls)).not.toContain("합성");
});
test("a posting detail that fails or hangs leaves only that line's text null (Review Focus 3, web side)", async () => {
  // 색인 {"9303": [k5], "9304": [k6], "9301": [k("합성 줄 하나")]}, 셋 다 excluded/none
  member("admin-a");
  const items = (await get("status=excluded_none")).body.items as { lineKey: string; text: string | null }[];
  expect(Object.fromEntries(items.map((i) => [i.lineKey, i.text]))).toEqual({ [k5]: null, [k6]: null, [k("합성 줄 하나")]: "합성 줄 하나" });
  expect(errors.calls).toEqual([["LV posting detail failed", { postingId: "9303", error: "Error: 백엔드 응답 500" }],
                                ["LV posting detail failed", { postingId: "9304", error: "TimeoutError" }]]);
});
test("20 lines a page, most postings first then line key; no backend address means no text", async () => {
  delete process.env.BACKEND_URL;   // 9310에 key(100..120) 21줄 excluded/none
  member("admin-a");
  const first = (await get("status=excluded_none")).body;
  expect([first.total, first.items.length, first.items[0].lineKey, first.items[0].text]).toEqual([21, 20, key(100), null]);
  expect((await get("status=excluded_none&offset=20")).body.items.map((i: { lineKey: string }) => i.lineKey)).toEqual([key(120)]);
  expect((await get("status=excluded_none&offset=40")).body).toMatchObject({ total: 21, items: [] });
  expect(requests).toEqual([]);
});
test("only an ADMIN gets the list; the switch off is 404 before the session", async () => {
  /* off → 404, calls []; 비로그인·게스트 → 401; member("member-a") → 403, 색인 자리를 폴더로 둬도 403(읽지 않음) */
});
test("a bad status or offset is 400", async () => {
  member("admin-a");
  for (const q of ["", "status=mapped", "status=excluded_qsh", "status=failed&offset=-1", "status=failed&offset=1.5", "status=failed&offset=x", "status=failed&offset=100001"])
    expect((await get(q)).status, q).toBe(400);
});
test("an unreadable line store is 500 and the log has the error name only", async () => {
  /* postings.json 폴더 → 500 "매핑 줄 목록을 불러오지 못했어요.", [["LV mapping lines failed", { error: "Error" }]], 경로 없음 */
});
```
- [ ] **Step 2: 실행 → FAIL**
  - 명령: `npx playwright test --config=playwright.contract.config.ts tests/lv-stat-lines-contract.spec.ts -g "line key|mapping lines api"`
  - 예상: `Cannot find module '@/lib/server/lv-mapping'`.
- [ ] **Step 3: 구현** (`import "server-only"`)
  - `lineKey(text)`: Task A2 `lines.normalize`와 같은 글을 만든 뒤 UTF-8 sha256 16진수다. 정리한 글이 비면 null이다.
    - 차례: NFC → Unicode White_Space 25자의 묶음을 한 칸으로 → 앞뒤의 U+0000–U+0020을 지운다.
    - 정규식은 이스케이프로만 쓴다: 공백 묶음은 `/[\t\n\v\f\r \x85\xa0\u{1680}\u{2000}-\u{200a}\u{2028}\u{2029}\u{202f}\u{205f}\u{3000}]+/gu`, 앞뒤 지우기는 `/^[\x00-\x20]+|[\x00-\x20]+$/gu`다. `\u{…}`를 쓰므로 `u` 깃발이 있어야 한다(`tsconfig` target ES2017이라 쓸 수 있다). 날 특수 공백 글자는 소스에 넣지 않는다(날 U+2028·U+2029는 JS 정규식 리터럴 안에서 SyntaxError).
    - 소스·시험에는 `\u` 뒤에 16진수 네 자리를 붙이는 꼴을 쓰지 않는다(제어 글자도 마찬가지다). 도구 호출 글에서 그 꼴은 날 글자로 풀린다(2026-11-28 이 계획을 쓰며 확인함). JS는 `\u{…}`(정규식 리터럴은 `u` 깃발)·`\xHH`만 쓰고, 제어 글자는 `\x85`·`\x1f`·`\x01`로 쓴다. Step 4의 소스 검사가 이것을 본다.
    - JS `\s`·`trim()`은 쓰지 않는다. U+0085를 공백으로 보지 않고 U+FEFF는 공백으로 보며, 끝의 U+0001–U+0008·U+000E–U+001F를 지우지 않기 때문이다.
  - `mappingLines`
    - 줄 목록은 색인과 기록으로 그때 만든다(따로 둔 목록 파일은 없다).
    - 색인에서 줄마다 공고 목록을 만든다(`lineKeys`는 한 번씩).
    - 기록은 64개씩 읽는다(「Claude 임시값」, 파일 열기 상한을 넘지 않게).
    - 상태가 맞는 것만 남긴다: `excluded_none` = `status excluded`이고 `reason none`.
    - 정렬: 공고 수가 많은 순, 같으면 lineKey 순.
    - 쪽마다 20줄, 공고 링크는 3개까지(「Claude 임시값」).
  - 줄 글
    - 쪽의 줄마다 첫 공고를 공고별로 한 번씩, 차례로 받는다: `fetch(\`${backendUrl()}/api/postings/${id}\`, { signal: AbortSignal.timeout(5000), cache: "no-store" })`.
    - 모든 단위의 필수·우대 항목을 `lineKey(item.text)`로 찾는다(키가 null인 항목은 건너뜀).
    - 실패하면 그 줄은 null이고, 서버 기록 `LV posting detail failed {postingId, error}`를 남긴다. `error`는 상태 오류면 `Error: 백엔드 응답 N`, 그 밖은 이름이다.
    - 백엔드 주소가 없으면 받지 않는다.
    - 저장·캐시하지 않고, 글을 기록에 남기지 않는다.
  - route
    - 순서: 스위치 → `user` → `isGuest` → `memberRole(current.id) === "ADMIN"` → 쿼리(`status` 셋, `offset`은 0~100000 정수, 기본 0) → `mappingLines`.
    - 헤더 `private, no-store`.
  - CONTRACT.md
    - `## 매핑 점검 (웹)`에 목록 API를 적는다: 관리자만, 쪽 20줄, 링크 3개, 줄 글은 그때 첫 공고 상세에서 찾고 저장하지 않음.
    - lineKey는 `## 공고 줄 기록 (lines/)`(Task A9)의 정의와 시험 값을 웹도 그대로 쓴다고 한 줄로 잇는다. 표는 그 절 하나에만 둔다.
    - `## 사용자에게 보이는 글`에 `관리자만 접근할 수 있습니다.`·`조회 조건을 확인해 주세요.`·`매핑 줄 목록을 불러오지 못했어요.`를 더한다.
- [ ] **Step 4: 실행 → PASS**
  - 같은 명령 → 8 passed. `npm run typecheck` PASS.
  - 소스 검사(날 글자): 이 작업이 쓴 파일에 날 특수 글자(U+00A0, U+1680, U+2000–U+200B, U+2028, U+2029, U+202F, U+205F, U+3000, U+FEFF)가 없어야 한다. 아래 명령(`frontend/`에서)은 파일마다 `<파일> []`을 찍는다.
```bash
for f in lib/server/lv-mapping.ts app/api/lv-stat/mapping/lines/route.ts types/lv-stat.ts tests/lv-stat-lines-contract.spec.ts ../lv-stat/service/CONTRACT.md; do
  python3 -I -c "import sys; bad={chr(c) for c in (0xa0,0x1680,*range(0x2000,0x200c),0x2028,0x2029,0x202f,0x205f,0x3000,0xfeff)}; t=open(sys.argv[1],encoding='utf-8').read().split(chr(10)); print(sys.argv[1], [i for i,l in enumerate(t,1) if bad & set(l)])" "$f"
done
```
  - 소스 검사(네 자리 꼴): `grep -nE '\\u[0-9a-fA-F]{4}' lib/server/lv-mapping.ts tests/lv-stat-lines-contract.spec.ts`는 아무것도 찍지 않는다(종료 코드 1).
- [ ] **Step 5: commit**
  - `git add frontend/lib/server/lv-mapping.ts frontend/app/api/lv-stat/mapping/lines/route.ts frontend/types/lv-stat.ts frontend/tests/lv-stat-lines-contract.spec.ts lv-stat/service/CONTRACT.md`
  - `git commit -m "feat(frontend): 관리자 전용 매핑 줄 목록 API(줄 글은 그때 읽음)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 37 (C10): 관리자 LV 줄 매핑 화면

**Files:**
- Create: `frontend/lib/lv-stat/mapping-view.ts`, `frontend/components/admin/lv-mapping-board.tsx`
- Modify: `frontend/app/(features)/admin/page.tsx` — `Admin`의 탭 분기에 `tab === "lv-mapping"`.
- Test: `frontend/tests/lv-stat-lines-contract.spec.ts`(describe `mapping view`)
- Docs: `lv-stat/service/CONTRACT.md` — `## 사용자에게 보이는 글`.

**Interfaces:**
- Consumes: Task C2 `LvMappingReport`, Task C8 `GET /api/lv-stat/mapping`, Task C9 `GET /api/lv-stat/mapping/lines`·`LvMappingLines`·`LvLineListStatus`, `ListPagination`(`components/shared/list-pagination`), `lvStatEnabled`.
- Produces:
  - `mappingSummaryLines(report: LvMappingReport): string[]` — 11줄, 차례 고정(아래 시험).
  - `lineStatusLabels: Record<LvLineListStatus, string>`
  - `lineCauseLabels: Record<string, string>` — 이유 8개(CONTRACT ADDITIONS 9).
  - `LvMappingBoard()`
  - 화면 주소는 `/admin?tab=lv-mapping`이다. 스위치가 꺼지면 `notFound()`. 운영에 죽은 탭이 보이지 않게 `featureSections.admin.tabs`에는 넣지 않는다.

- [ ] **Step 1: 실패하는 시험**
```ts
test("summary lines leave excluded lines out of the mapping rate", () => {
  expect(mappingSummaryLines(mappingReport())).toEqual([
    "공고 12개 · 줄 100개",
    "매핑 60줄 (85.7%) · 뺀 줄 30줄은 매핑률 분모에서 뺌",
    "뺀 줄: 코드 품질·보안·임베디드 10 · 카테고리 변수에 해당하지 못함 20",
    "못 정한 줄 7 · 실패한 줄 3",
    "이유별 줄: LLM 꺼짐 7 · 호출 실패 2 · 답 모양이 틀림 1",
    "출처: 팀 자료 30 · 규칙 20 · LLM 10",
    "카테고리별 줄: 프로그래밍 활용 12 · 운영 배포 9 · 백엔드 개발 30 · 데이터 엔지니어 4 · 데이터베이스 15 · 프론트엔드 앱 3 · AI 기술 6",
    "자주 나온 이름: Java 14 · Spring 11",
    "마지막 실행: 목록 13개(다 받음) · 상세 실패 0개 · 남은 공고 0개 · 다 끝남",
    "LLM 4번(Sonnet 3 · Haiku 1) · $0.0426 / $10",
    "LLM을 기다리는 줄 10 · 예상 $0.0310",
  ]);
});
test("the LLM cap shows, and no countable lines gives a dash (Review Focus 4, web side)", () => {
  const r = mappingReport();
  expect(mappingSummaryLines({ ...r, llm: { ...r.llm, usd: 10, capReached: true } })[9])
    .toBe("LLM 4번(Sonnet 3 · Haiku 1) · $10.0000 / $10 · 상한에 닿아 멈춤");
  expect(mappingSummaryLines({ ...r, lines: 30, byStatus: { mapped: 0, excluded_qsh: 10, excluded_none: 20, undecided: 0, failed: 0 } })[1])
    .toBe("매핑 0줄 (—) · 뺀 줄 30줄은 매핑률 분모에서 뺌");
});
test("an incomplete run, zero causes and an unknown cause key show as written (Review Focus 3, web side)", () => {
  const r = mappingReport(), zero = Object.fromEntries(Object.keys(r.byCause).map((c) => [c, 0]));
  const partial = mappingSummaryLines({ ...r, listComplete: false, postingsFailed: 5, postingsPending: 3,
    run: { ...r.run, complete: false }, byCause: { ...zero, new_cause: 2 } });
  expect(partial[8]).toBe("마지막 실행: 목록 13개(일부만 받음) · 상세 실패 5개 · 남은 공고 3개 · 다 끝나지 않음");
  // 끝까지 돌았지만 상세 실패가 있으면 run.complete가 거짓이다(Task A9). 끝 글은 run.complete만 본다.
  expect(mappingSummaryLines({ ...r, postingsFailed: 2, run: { ...r.run, complete: false } })[8])
    .toBe("마지막 실행: 목록 13개(다 받음) · 상세 실패 2개 · 남은 공고 0개 · 다 끝나지 않음");
  expect(partial[4]).toBe("이유별 줄: new_cause 2");
  expect(mappingSummaryLines({ ...r, byCause: zero })[4]).toBe("이유별 줄: 없음");
});
test("status labels", () => expect(lineStatusLabels).toEqual({
  excluded_none: "카테고리 변수에 해당하지 못함", undecided: "못 정한 줄", failed: "실패한 줄" }));
```
- [ ] **Step 2: 실행 → FAIL**
  - 명령: `npx playwright test --config=playwright.contract.config.ts tests/lv-stat-lines-contract.spec.ts -g "mapping view"`
  - 예상: `Cannot find module '@/lib/lv-stat/mapping-view'`.
- [ ] **Step 3: 구현**
  - 매핑률 = `mapped ÷ (mapped + undecided + failed)`, 소수 첫째 자리 `%`. 분모가 0이면 `—`. 금액은 `toFixed(4)`, 상한은 `capUsd` 그대로.
  - 이유별 줄: 0인 이유는 뺀다. `lineCauseLabels`의 차례로 이름을 쓰고, 모르는 키는 그 뒤에 키 이름 그대로(키 차례) 쓴다. 모두 0이면 `없음`.
  - '마지막 실행' 줄: `listComplete`면 '다 받음', 아니면 '일부만 받음'. 끝 글은 `run.complete`만 본다: 참이면 '다 끝남', 거짓이면 '다 끝나지 않음'(끝까지 돌았어도 상세 실패가 있으면 거짓이다, Task A9).
  - LLM 줄: n = `llm.calls`. Sonnet a·Haiku b는 `llm.byModel` 중 이름이 `claude-sonnet-`·`claude-haiku-`로 시작하는 것의 `calls` 합이다.
  - 자주 나온 이름이 없으면 `자주 나온 이름: 없음`.
  - 보드(`"use client"`, `ClosedPostingsBoard`와 같은 꼴·같은 CSS 클래스)
    - 제목 `LV 공고 줄 매핑`, 숫자 줄을 보인다. 숫자가 없으면(`report: null`) `아직 매핑 점검 숫자가 없어요.`.
    - 상태 단추 셋(`lineStatusLabels`), 줄 목록(글이 null이면 `줄 글을 불러오지 못했어요.`, 줄이 없으면 `해당하는 줄이 없어요.`), 공고 링크, `ListPagination`(20).
    - 오류 글(API 글 그대로)과 `다시 시도`.
  - 관리자 화면 분기는 RDS 관리자 확인 뒤에 있어 CI 시험이 닿지 않는다. 스테이징에서 ADMIN 계정으로 확인한다(DEPENDENCIES).
  - CONTRACT.md `## 사용자에게 보이는 글`에 이 화면의 글을 더한다: 제목, 숫자 줄 11개의 꼴('다 받음'·'일부만 받음'·'다 끝남'·'다 끝나지 않음' 포함), 이유 이름 8개, 상태 단추 셋, `아직 매핑 점검 숫자가 없어요.`, `해당하는 줄이 없어요.`, `줄 글을 불러오지 못했어요.`, `다시 시도`.
- [ ] **Step 4: 실행 → PASS(파트 C 전체 확인 포함)**
  - 같은 명령 → 4 passed.
  - `npm run lint && npm run typecheck && npm run test:api-contract && npm run build` 모두 PASS.
  - `npx playwright test tests/lv-stat-analysis.spec.ts tests/job-category-comparison.spec.ts` PASS.
- [ ] **Step 5: commit**
  - `git add frontend/lib/lv-stat/mapping-view.ts frontend/components/admin/lv-mapping-board.tsx "frontend/app/(features)/admin/page.tsx" frontend/tests/lv-stat-lines-contract.spec.ts lv-stat/service/CONTRACT.md`
  - `git commit -m "feat(frontend): 관리자 LV 줄 매핑 화면" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`

---


---

## 파트 D(뒤) — 배포·CI·최종 확인

(공통 규칙은 파트 D(앞)과 같다.)


### Task 38 (D5): 작업자 LLM venv(anthropic, 해시 고정)를 판마다 만들고 그 python3로 작업자를 돌림

**Files:**
- Modify: `deploy/lv-stat/deploy_worker.sh`: 머리 설명, '# 1) 새 판' 뒤('# 2) 자체 점검' 앞)에 새 '# 1b) LLM venv', '# 2) 자체 점검'의 python, 유닛 글의 `ExecStart=` 줄
- Modify: `.github/workflows/cd.yml`: `staging-lv-worker` 잡의 `timeout-minutes`(10 → 15)
- Modify: `deploy/lv-stat/README.md`('무엇이 어디서 도나'에 'LLM venv' 줄, '배포 순서' 줄, '되돌리기', '시험'), `lv-stat/service/CONTRACT.md`(`## 작업자 실행`의 'Python 3.10 이상, 표준 라이브러리와 `git`만' 줄)
- Test: `deploy/lv-stat/tests/test_deploy_worker.py`(`setUpClass`의 python3 껍데기, `FAKE_WORKER`, `make_source(lock=None)`, 새 도우미와 시험 6개), `deploy/lv-stat/tests/test_workflow_wiring.py`(시험 1개)

**Interfaces:**
- Consumes: C6. 실제 배포에서는 A11의 `lv-stat/service/requirements-llm.lock`(R6). 이 작업의 시험은 합성 꾸러미를 쓴다.
- Produces:
  - `<판>/venv/`와 다 만든 표시 `<판>/venv/.lv-ready`. 만든 기록 `~/lv-stat/staging/venv-build.log`(0600, 만들 때마다 새로 씀).
  - 유닛: venv가 있으면 `ExecStart=<base>/current/venv/bin/python3 -I -u <base>/current/service/worker.py --data-dir <lvdata>`, 없으면 시스템 python3. 그래서 작업자의 `sys.executable`이 venv python3이고, A10의 `start_mapping`이 `sys.executable`로 띄우는 매핑 자식도 venv에서 돈다(R8).
  - 자체 점검은 새 판의 venv python3(`<판>/venv/bin/python3`)로 돈다.
  - CI 로그의 LLM venv 줄은 정확히 하나(D6의 `LLM 스위치:` 줄과 별개): `LLM venv: anthropic <판>` / `::warning::LLM venv 를 만들지 못해 LLM 없이 돕니다(규칙만)…` / `::warning::requirements-llm.lock 이 없어 LLM venv 없이 돕니다(규칙만)`.
  - 시험용 환경 변수 `LV_PIP_FIND_LINKS=<폴더>`: pip이 `--no-index --find-links <폴더>`로 돌아 네트워크를 쓰지 않는다.
  - 시험 도우미 `build_package(folder: Path, sdist=False) -> str`(sha256), `lock_line(digest) -> str`, `exec_line()`, `selfcheck_python()`.

- [ ] **Step 1: 실패하는 시험.**
  - `build_package`(합성 `anthropic 0.0.1`, 진짜 SDK 아님): zipfile로 `anthropic-0.0.1-py3-none-any.whl`. 안에 `anthropic/__init__.py` = `SYNTHETIC = True\n`, `METADATA`, `WHEEL`(`Tag: py3-none-any`, `Root-Is-Purelib: true`), 파일마다 sha256 urlsafe base64를 적은 `RECORD`. `sdist=True`면 tarfile로 `anthropic-0.0.1.tar.gz`(`PKG-INFO`만). 돌려주는 값은 파일 sha256(hex). `lock_line(d)` = `f'anthropic==0.0.1 \\\n    --hash=sha256:{d}\n'`.
  - python3 껍데기: `PY_NO_ENSUREPIP = 'if [ "$1" = -m ] && [ "$2" = venv ] && [ -f "$STUB_DIR/no-ensurepip" ]; then echo "The virtual environment was not created successfully because ensurepip is not available." >&2; exit 1; fi\n'`를 `setUpClass`가 만드는 python3 껍데기의 exec 앞에만 넣는다.
  - `FAKE_WORKER` 자체 점검: `import anthropic`이 되면 `anthropic yes`, 아니면 `anthropic no`를 `sys.executable`과 함께 `selfcheck-python.txt`에 쓴다(f-string 안이라 `\\n`).
  - `make_source(path, fail=False, crash_loop=False, lock=None)`: lock이 있으면 `requirements-llm.lock`을 쓴다.
```python
    def test_llm_venv_is_built_from_the_lock_and_the_worker_runs_in_it(self):
        wheels = Path(self.temp.name).resolve() / 'wheels'
        src = self.make_source(Path(self.temp.name).resolve() / 'llm', lock=lock_line(build_package(wheels)))
        r = self.run_script(sha(1), src=src, LV_PIP_FIND_LINKS=str(wheels))
        self.assertEqual(r.returncode, 0, r.stderr)
        venv = self.base / 'releases' / sha(1) / 'venv'
        self.assertTrue((venv / '.lv-ready').is_file())
        got = subprocess.run([str(venv / 'bin/python3'), '-I', '-c', 'import anthropic; print(anthropic.SYNTHETIC)'],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(got.stdout.strip(), 'True', got.stderr)
        self.assertEqual(self.exec_line(), f'ExecStart={self.base}/current/venv/bin/python3 -I -u {self.base}/current/service/worker.py'
                                           f' --data-dir {self.home}/career-data-staging/lv-stat')
        self.assertEqual(self.selfcheck_python(), (str(venv / 'bin/python3'), 'anthropic yes'))
        self.assertIn('LLM venv: anthropic 0.0.1', r.stdout.splitlines())
        log = self.base / 'venv-build.log'
        self.assertEqual(stat.S_IMODE(log.stat().st_mode), 0o600)
        self.assertNotIn('Successfully installed', r.stdout + r.stderr)       # pip 출력은 서버 파일에만
        self.assertIn('Successfully installed', log.read_text(encoding='utf-8'))

    def test_a_lock_whose_hash_does_not_match_leaves_no_venv_and_warns(self):   # Review Focus 4(배포 쪽)
        wheels = Path(self.temp.name).resolve() / 'wheels'
        build_package(wheels)
        src = self.make_source(Path(self.temp.name).resolve() / 'llm', lock=lock_line('0' * 64))
        r = self.run_script(sha(1), src=src, LV_PIP_FIND_LINKS=str(wheels))
        self.assertEqual(r.returncode, 0, r.stderr)                           # LLM 없이 규칙만으로 돈다
        self.assertFalse((self.base / 'releases' / sha(1) / 'venv').exists())
        self.assertNotIn('/venv/', self.exec_line())
        self.assertIn('::warning::LLM venv 를 만들지 못해 LLM 없이 돕니다(규칙만)', r.stdout)
        self.assertNotIn('HASHES', r.stdout + r.stderr)
        self.assertIn('HASHES', (self.base / 'venv-build.log').read_text(encoding='utf-8'))

    def test_an_sdist_is_never_installed(self):          # --only-binary=:all:: 설치 중에 꾸러미 코드가 돌지 않게
        sdists = Path(self.temp.name).resolve() / 'sdists'
        src = self.make_source(Path(self.temp.name).resolve() / 'llm', lock=lock_line(build_package(sdists, sdist=True)))
        r = self.run_script(sha(1), src=src, LV_PIP_FIND_LINKS=str(sdists))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.base / 'releases' / sha(1) / 'venv').exists())
        self.assertIn('::warning::LLM venv 를 만들지 못해', r.stdout)

    def test_without_ensurepip_on_the_server_it_warns_and_runs_on_system_python(self):
        (self.stub / 'no-ensurepip').write_text('1')
        wheels = Path(self.temp.name).resolve() / 'wheels'
        src = self.make_source(Path(self.temp.name).resolve() / 'llm', lock=lock_line(build_package(wheels)))
        r = self.run_script(sha(1), src=src, LV_PIP_FIND_LINKS=str(wheels))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('python3-venv', r.stdout)
        self.assertIn('ensurepip', (self.base / 'venv-build.log').read_text(encoding='utf-8'))
        self.assertNotIn('/venv/', self.exec_line())
        self.assertNotIn('/venv/', self.selfcheck_python()[0])

    def test_the_same_commit_reuses_its_venv_and_retries_one_that_failed(self):
        root = Path(self.temp.name).resolve()
        wheels, empty = root / 'wheels', root / 'empty'
        empty.mkdir()
        src = self.make_source(root / 'llm', lock=lock_line(build_package(wheels)))
        self.assertEqual(self.run_script(sha(1), src=src, LV_PIP_FIND_LINKS=str(empty)).returncode, 0)    # 받을 꾸러미 없음
        self.assertNotIn('/venv/', self.exec_line())
        self.assertEqual(self.run_script(sha(1), src=src, LV_PIP_FIND_LINKS=str(wheels)).returncode, 0)   # 같은 커밋: 다시 만듦
        ready = self.base / 'releases' / sha(1) / 'venv' / '.lv-ready'
        self.assertTrue(ready.is_file())
        self.assertIn('/current/venv/bin/python3 ', self.exec_line())
        os.utime(ready, (1, 1))
        r = self.run_script(sha(1), src=src, LV_PIP_FIND_LINKS=str(empty))                                # 만든 venv를 그대로
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(ready.stat().st_mtime, 1)
        self.assertIn('LLM venv: anthropic 0.0.1', r.stdout.splitlines())

    def test_without_a_lock_there_is_no_venv(self):
        r = self.run_script(sha(1))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.base / 'releases' / sha(1) / 'venv').exists())
        self.assertIn('requirements-llm.lock 이 없어 LLM venv 없이 돕니다(규칙만)', r.stdout)
```
  `test_workflow_wiring.py`:
```python
    def test_worker_deploy_job_has_time_to_build_the_venv(self):
        job = self.cd[self.cd.index('\n  staging-lv-worker:'):self.cd.index('\n  rds-migrate:')]
        self.assertIn('timeout-minutes: 15', job)
```
- [ ] **Step 2: 실행, FAIL 확인.** `bash -n deploy/lv-stat/deploy_worker.sh && PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s deploy/lv-stat/tests -v`. 새 시험 7개가 FAIL(venv가 없고, 경고 줄이 없고, timeout이 10).
- [ ] **Step 3: 구현.** '1) 새 판'의 `rel=$(cd "$rel" && pwd -P)` 뒤에 아래 단계를 둔다(macOS bash 3.2는 `set -u`에서 빈 배열을 펼치지 못해 `${…:+…}`를 쓴다). 자체 점검은 `"${vpy:-$py}" -I "$rel/service/worker.py" --self-check …`. 유닛 글 앞에 `exec_py=${vpy:+$base/current/venv/bin/python3}; exec_py=${exec_py:-$py}`를 두고 `ExecStart=$exec_py -I -u $base/current/service/worker.py --data-dir $lvdata`. cd.yml `staging-lv-worker`의 `timeout-minutes: 15`.
```bash
# 1b) LLM venv(줄 분류 LLM 모듈의 anthropic 만, 해시 고정). 못 만들면 venv 없이(규칙만) 계속한다. pip 출력은 서버 파일에만
lock=$rel/service/requirements-llm.lock; venv=$rel/venv; venv_log=$base/venv-build.log; vpy=''
if [ -f "$venv/.lv-ready" ]; then
  vpy=$venv/bin/python3
elif [ -f "$lock" ]; then
  rm -rf "$venv"; (umask 077 && : > "$venv_log") && chmod 600 "$venv_log"
  if with_timeout 120 "$py" -m venv "$venv" >>"$venv_log" 2>&1 &&
     with_timeout 300 "$venv/bin/python3" -I -m pip --isolated install --no-input --disable-pip-version-check \
       --require-hashes --only-binary=:all: --no-deps \
       ${LV_PIP_FIND_LINKS:+--no-index --find-links "$LV_PIP_FIND_LINKS"} -r "$lock" >>"$venv_log" 2>&1 &&
     "$venv/bin/python3" -I -c 'import anthropic' >>"$venv_log" 2>&1; then
    touch "$venv/.lv-ready"; vpy=$venv/bin/python3
  else
    rm -rf "$venv"
    echo "::warning::LLM venv 를 만들지 못해 LLM 없이 돕니다(규칙만). 까닭은 EC2 의 $venv_log 에 있습니다(Ubuntu 는 python3-venv 꾸러미가 있어야 venv 를 만듭니다)"
  fi
else
  echo "::warning::requirements-llm.lock 이 없어 LLM venv 없이 돕니다(규칙만)"
fi
[ -z "$vpy" ] || echo "LLM venv: anthropic $("$vpy" -I -c 'import importlib.metadata as m; print(m.version("anthropic"))' 2>/dev/null)"
```
  문서:
  - README '무엇이 어디서 도나'에 'LLM venv' 줄: venv 위치와 lock(A11), `.lv-ready`, 작업자가 venv python3(없으면 시스템 python3, 그때 LLM 없이 규칙만)로 돈다는 것, `venv-build.log`. EC2 조건: venv를 만들려면 `python3-venv`가 있어야 한다(2026-11-28 CD 로그 `서버: Python 3.12.3`이면 `python3.12-venv`). 없으면 경고가 남고 LLM 없이 돈다. 설치는 사용자가 EC2에서 `sudo apt-get install -y python3.12-venv`(Claude는 EC2에 들어가지 않음).
  - '배포 순서' 줄에 venv 단계: 같은 커밋이면 다시 쓰고, 못 만들었던 것은 다시 만들어 본다.
  - '되돌리기': venv가 없는 판(1판)으로 손으로 되돌릴 때는 서비스 파일의 `ExecStart`를 시스템 `python3`으로 바꾸고 `sudo systemctl daemon-reload`를 먼저 한다.
  - '시험': 합성 wheel과 `LV_PIP_FIND_LINKS`를 쓰고 네트워크가 없다. `python3 -m venv`(ensurepip)가 있어야 한다.
  - CONTRACT 'Python 3.10 이상…' 줄 끝에 "(예외는 줄 분류 LLM 모듈의 `anthropic` 하나, 아래)" 그 뒤에 "판 폴더에 `venv/.lv-ready`가 있으면 systemd는 그 venv의 python3로 작업자를 돌린다(매핑 자식도 `sys.executable`로 같은 venv). 표준 라이브러리 밖의 꾸러미는 LLM 모듈(A7)의 `anthropic`(A11 `requirements-llm.lock`, 해시 고정) 하나다. venv가 없으면 시스템 python3로 돌고 `anthropic`을 불러오지 못하므로 줄 분류는 규칙만 쓴다(원인 `no_sdk`)."
- [ ] **Step 4: 실행, PASS 확인.** 같은 명령을 3.12와 3.10으로. 모두 OK(venv 시험 6개는 각 몇 초).
- [ ] **Step 5: commit.** `git add deploy/lv-stat/deploy_worker.sh deploy/lv-stat/tests/test_deploy_worker.py deploy/lv-stat/tests/test_workflow_wiring.py .github/workflows/cd.yml deploy/lv-stat/README.md lv-stat/service/CONTRACT.md && git commit -m "feat(deploy): 작업자 LLM venv(anthropic, 해시 고정)를 판마다 만들고 그 python3로 작업자를 돌림" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 39 (D6): Anthropic 키 Secret과 LLM 스위치 변수를 작업자 환경 파일에, 백엔드 주소를 유닛에 넣음

**Files:**
- Modify: `deploy/lv-stat/deploy_worker.sh`: 머리 설명의 '비밀'·'사용' 줄, 토큰 단락(D3이 `unset`을 둔 곳 → 비밀·스위치 받기), 유닛 글(`EnvironmentFile=` 다음에 `Environment=LV_BACKEND_URL`), `write_env()`, 맨 끝 결과 줄(`$svc 같은 판…`·`$svc → …`)의 바로 앞
- Modify: `.github/workflows/cd.yml`: `staging-lv-worker` 잡 'Deploy staging LV analysis worker' 단계의 `env`
- Modify: `deploy/lv-stat/README.md`(새 절 '## Anthropic 키 (Secret `STAGING_LV_ANTHROPIC_API_KEY`)', '## LLM 스위치 (변수 `STAGING_LV_LLM`)', '## 작업자 다시 배포(배포 잡 다시 돌리기)', '## 서버에서 매핑만 손으로 돌리기', '무엇이 어디서 도나'의 '토큰 파일' 줄, '## GitHub 토큰' 절의 '바로 넣으려면 …(workflow_dispatch)' 문장), `lv-stat/service/CONTRACT.md`(`## 작업자 실행`의 '환경 변수' 줄, A10이 적은 환경 변수와 합침), 루트 `README.md`('관리자 설정'의 Secrets 항목에 두 줄)
- Test: `deploy/lv-stat/tests/test_deploy_worker.py`(머리 상수·`SECRETS`, `FAKE_WORKER`, `run_script(key=None, llm=None)`, 새 도우미 `env_text`, 1판 시험의 환경 파일 기대 글, `test_unit_file_contents`, D3 export 시험 넓힘, 새 시험 7개), `deploy/lv-stat/tests/test_workflow_wiring.py`(시험 1개)

**Interfaces:**
- Consumes: C6, R2, R29. D3 `run_script(shell_env=)`. A10의 CLI `--map-postings [--retry-failed]`(README의 서버용 명령이 가리킴).
- Produces:
  - 배포 입력 env(`staging-lv-worker` 잡에만): `LV_GITHUB_TOKEN`(Secret `STAGING_LV_GITHUB_TOKEN`), `LV_ANTHROPIC_API_KEY`(Secret `STAGING_LV_ANTHROPIC_API_KEY`), `LV_LLM_ENABLED`(Actions **변수** `STAGING_LV_LLM`, 비밀 아님, R2).
  - 키 형식 `^sk-ant-[A-Za-z0-9_-]+$`(앞뒤 공백·줄바꿈은 걷음). 아니면 아무것도 바꾸지 않고 2로 끝나며 값은 찍지 않는다.
  - 스위치 값은 `on`·`off`·빈 값(= `off`)만. 그 밖이면 2로 끝나고 아무것도 바꾸지 않는다: `STAGING_LV_LLM 은 on 또는 off 여야 합니다(비우면 off) — 서비스는 그대로`.
  - 작업자 환경 파일 `~/career-data-staging/lv-worker.env`(0600)의 줄 차례: `LV_GITHUB_TOKEN=…`(있을 때), `ANTHROPIC_API_KEY=…`(있을 때), `LV_LLM_ENABLED=on|off`(**늘**), 그 밖의 줄(그대로). 빈 Secret은 그 줄의 서버 값을 둔다. 스위치는 늘 변수 값으로 다시 쓴다(서버 파일에서 손으로 바꾼 값은 다음 배포가 덮는다). 같은 내용이면 파일을 다시 쓰지 않는다.
  - 환경 파일 줄: `작업자 환경 파일을 썼습니다(소유자만 읽음, 비밀값은 찍지 않음; GitHub 토큰 있음|없음, Anthropic 키 있음|없음): <path>` 또는 `작업자 환경 파일 그대로(같은 내용; GitHub 토큰 …, Anthropic 키 …): <path>`. 스위치가 on인데 키가 없으면 `::warning::LLM 스위치가 on 인데 Anthropic 키가 없습니다 — 줄 분류는 규칙만(no_key)`.
  - 스위치 상태 줄(R29): 배포가 성공하면 맨 끝 결과 줄 바로 앞에 `LLM 스위치: on` 또는 `LLM 스위치: off`를 한 번 찍는다(이제 도는 작업자의 환경 파일 값). 실패한 배포(2·1로 끝남)는 찍지 않는다. 키는 어느 줄에도 찍지 않는다. 다시 돌린 배포 잡이 변수 값을 받았는지 이 줄로 본다(D8 '작업자 다시 켜기').
  - 유닛 줄 `Environment=LV_BACKEND_URL=http://127.0.0.1:18081`(셸 변수 `backend_url`, `deploy/backend/staging_config.py` `BACKEND_URL`과 같은 값). 스위치는 유닛에 넣지 않는다(환경 파일에만).
  - 비밀을 담는 셸 이름(`token key t k old_t old_k rest line`)은 첫머리에서 `unset`한다.
  - README '작업자 다시 배포'(R28·R29): develop의 최신 CD 실행에서 `staging-lv-worker` 잡만 `gh run rerun <run-id> --job <job-id>`로 다시 돌리는 절차, 다시 돈 잡이 변수의 옛 값을 보이거나 그 잡이 건너뜀이면 `lv-stat/service/` 아래 문서만 바꾼 커밋으로 새 작업자 배포를 부르는 대안. `workflow_dispatch`는 쓰지 않는다. D8이 같은 절차를 쓴다.
  - 시험 도우미 `run_script(…, key=None, llm=None)`(`LV_ANTHROPIC_API_KEY`·`LV_LLM_ENABLED`를 준다. 물려받은 `ANTHROPIC_API_KEY`·`LV_ANTHROPIC_API_KEY`·`LV_LLM_ENABLED`는 지운다), `env_text(token=None, key=None, llm='off', rest='')`.

- [ ] **Step 1: 실패하는 시험.**
  - 합성 키: `KEY = 'sk-ant-' + 'api03-' + 'Fake0Key1For2Tests3Only4xyz'`, `ROTATED_KEY = 'sk-ant-' + 'api03-' + 'Second0Fake1Key2' * 2`(시험용 가짜 값, 스캐너가 진짜 키로 보지 않게 나눠 씀). `SECRETS`에 더하면 출력·인자·자식 환경 검사가 키에도 걸린다.
  - `FAKE_WORKER` 자체 점검: `selfcheck-key.txt`에 `('key-present' if ('ANTHROPIC_API_KEY' in os.environ or 'LV_ANTHROPIC_API_KEY' in os.environ) else 'key-absent') + (' llm-present' if 'LV_LLM_ENABLED' in os.environ else ' llm-absent')`(f-string이라 중괄호를 쓰지 않는다).
  - 도우미:
```python
    def env_text(self, token=None, key=None, llm='off', rest=''):
        """작업자 환경 파일의 기대 글: 토큰·키(있을 때만), LLM 스위치(늘), 그 밖의 줄."""
        return ((f'LV_GITHUB_TOKEN={token}\n' if token else '') + (f'ANTHROPIC_API_KEY={key}\n' if key else '')
                + f'LV_LLM_ENABLED={llm}\n' + rest)
```
  - 1판 시험의 기대 글을 바꾼다(스위치 줄이 늘 생김): `test_token_file_is_owner_only_and_value_never_printed_or_inherited` → `self.env_text(token=TOKEN)`, `test_new_token_replaces_old_and_leaves_no_copy_of_old` → `env_text(token=ROTATED_TOKEN)`, `test_empty_secret_keeps_existing_token_file` → `env_text(token='kept')`, 두 되돌리기 시험 → `env_text(token=TOKEN)`, `test_self_check_failure_leaves_running_worker_alone`의 마지막 줄 → `self.assertEqual(self.envfile.read_text(), self.env_text())`(첫 배포가 스위치만 썼고 실패한 배포는 바꾸지 않음). `test_empty_secret_without_file_creates_nothing`은 아래로 바꾼다. D3 export 시험은 `shell_env={n: 'inherited-not-a-secret' for n in ('token', 'key', 't', 'k', 'old_t', 'old_k', 'rest', 'line')}, key=KEY`, 기대 `env_text(token=TOKEN, key=KEY)`. `test_unit_file_contents`의 `want`에 `'Environment=LV_BACKEND_URL=http://127.0.0.1:18081'`.
  - 새 시험:
```python
    def test_empty_secrets_without_a_file_write_only_the_llm_switch(self):   # 1판 test_empty_secret_without_file_creates_nothing 을 바꿈
        r = self.run_script(sha(1))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.envfile.read_text(), self.env_text())
        self.assertEqual(stat.S_IMODE(self.envfile.stat().st_mode), 0o600)
        self.assertIn(f'EnvironmentFile=-{self.envfile}', self.unit.read_text())

    def test_anthropic_key_goes_to_the_worker_env_file_only(self):
        r = self.run_script(sha(1), token=TOKEN, key=f' {KEY}\n')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.envfile.read_text(), self.env_text(token=TOKEN, key=KEY))
        self.assertEqual(stat.S_IMODE(self.envfile.stat().st_mode), 0o600)
        self.assertEqual(self.holders(KEY), [self.envfile])
        self.assertNotIn(KEY, self.unit.read_text())
        self.assertEqual((self.home / 'career-data-staging/lv-stat/selfcheck-key.txt').read_text(), 'key-absent llm-absent')
        self.assertIn('GitHub 토큰 있음, Anthropic 키 있음)', r.stdout)
        self.assertIn('LLM 스위치: off', r.stdout.splitlines())

    def test_llm_switch_comes_from_the_variable_and_defaults_to_off(self):   # R2, R29
        for value, want in ((None, 'off'), ('', 'off'), ('off', 'off'), ('on', 'on')):
            with self.subTest(value=value):
                r = self.run_script(sha(1), token=TOKEN, key=KEY, llm=value)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(self.envfile.read_text(), self.env_text(token=TOKEN, key=KEY, llm=want))
                # 환경 파일을 썼든 그대로든 스위치 줄은 한 번(R29: 다시 돌린 배포가 변수 값을 받았는지 본다)
                self.assertEqual([l for l in r.stdout.splitlines() if l.startswith('LLM 스위치:')], [f'LLM 스위치: {want}'])
                self.assertNotIn('LV_LLM_ENABLED', self.unit.read_text())

    def test_llm_switch_rejects_anything_but_on_or_off_without_changes(self):
        self.envfile.parent.mkdir(parents=True)
        self.envfile.write_text(self.env_text(token=TOKEN))
        for bad in ('yes', 'ON', 'true', ' on'):
            with self.subTest(bad=bad):
                r = self.run_script(sha(1), llm=bad)
                self.assertEqual(r.returncode, 2)
                self.assertIn('STAGING_LV_LLM 은 on 또는 off', r.stderr)
                self.assertEqual(self.envfile.read_text(), self.env_text(token=TOKEN))
                self.assertEqual(self.log(), '')

    def test_an_empty_secret_keeps_that_line_from_the_server_file(self):
        self.envfile.parent.mkdir(parents=True)
        self.envfile.write_text(f'LV_GITHUB_TOKEN={TOKEN}\nANTHROPIC_API_KEY={KEY}\nLV_LLM_ENABLED=on\nLV_EXTRA=1\n')
        # 키 Secret 이 빔: 서버 키 그대로. 스위치는 변수(없음 → off)가 서버 값(on)을 덮는다
        self.assertEqual(self.run_script(sha(1), token=ROTATED_TOKEN).returncode, 0)
        self.assertEqual(self.envfile.read_text(), self.env_text(token=ROTATED_TOKEN, key=KEY, rest='LV_EXTRA=1\n'))
        self.assertEqual(self.run_script(sha(2), key=ROTATED_KEY, llm='on').returncode, 0)   # 토큰 Secret 이 빔: 서버 토큰 그대로
        self.assertEqual(self.envfile.read_text(),
                         self.env_text(token=ROTATED_TOKEN, key=ROTATED_KEY, llm='on', rest='LV_EXTRA=1\n'))
        self.assertEqual(self.holders(KEY), [])
        self.assertEqual(stat.S_IMODE(self.envfile.stat().st_mode), 0o600)

    def test_switch_on_without_a_key_warns_that_it_runs_rules_only(self):   # Review Focus 4(배포 쪽)
        r = self.run_script(sha(1), token=TOKEN, llm='on')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.envfile.read_text(), self.env_text(token=TOKEN, llm='on'))
        self.assertIn('Anthropic 키 없음)', r.stdout)
        self.assertIn('LLM 스위치: on', r.stdout.splitlines())
        self.assertIn('::warning::LLM 스위치가 on 인데 Anthropic 키가 없습니다', r.stdout)

    def test_malformed_key_is_refused_without_echo(self):
        for bad in ('sk-ant-' + 'bad value with spaces', TOKEN):                 # 빈칸, GitHub 토큰을 잘못 넣음
            with self.subTest(bad=bad[:6]):
                r = self.run_script(sha(1), key=bad)
                self.assertEqual(r.returncode, 2)
                self.assertNotIn('bad value', r.stdout + r.stderr)
                self.assertIn('STAGING_LV_ANTHROPIC_API_KEY 형식이', r.stderr)
                self.assertFalse(self.envfile.exists())
                self.assertEqual(self.log(), '')

    def test_a_failed_deploy_puts_the_old_key_and_switch_back(self):
        self.assertEqual(self.run_script(sha(1), token=TOKEN, key=KEY).returncode, 0)
        self.set_active(False)
        r = self.run_script(sha(2), token=TOKEN, key=ROTATED_KEY, llm='on')
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.envfile.read_text(), self.env_text(token=TOKEN, key=KEY))   # 스위치도 옛 값(off)
        self.assertEqual(self.holders(ROTATED_KEY), [])
        self.assertNotIn('LLM 스위치:', r.stdout)                                       # 실패한 배포는 스위치 줄을 찍지 않는다(R29)
```
  `test_workflow_wiring.py`:
```python
    def test_worker_deploy_gets_the_secrets_and_the_llm_variable_by_name_and_no_other_job_does(self):
        job = self.cd[self.cd.index('\n  staging-lv-worker:'):self.cd.index('\n  rds-migrate:')]
        self.assertIn('LV_GITHUB_TOKEN: ${{ secrets.STAGING_LV_GITHUB_TOKEN }}', job)
        self.assertIn('LV_ANTHROPIC_API_KEY: ${{ secrets.STAGING_LV_ANTHROPIC_API_KEY }}', job)
        self.assertIn('LV_LLM_ENABLED: ${{ vars.STAGING_LV_LLM }}', job)
        for name in ('STAGING_LV_ANTHROPIC_API_KEY', 'STAGING_LV_LLM'):
            self.assertEqual(self.cd.count(name), 1, name)
        self.assertIn("github.ref_name == 'develop'", job)
        self.assertNotIn('\n    name:', job)   # R29: 다시 돌리기는 잡 이름 staging-lv-worker 로 잡을 찾는다
```
- [ ] **Step 2: 실행, FAIL 확인.** D5와 같은 명령. 키 시험은 FAIL(스크립트가 `LV_ANTHROPIC_API_KEY`를 지우지 않아 `토큰 값이 외부 명령의 환경에 나옴`, 파일에 키 줄 없음). 스위치 시험과 바꾼 1판 시험은 스위치 줄(환경 파일의 `LV_LLM_ENABLED=`, 출력의 `LLM 스위치:`)이 없어 FAIL. 잘못된 스위치는 거절되지 않아 FAIL. 유닛 줄·cd 시험도 FAIL.
- [ ] **Step 3: 구현.**
  - 첫머리(D3의 `unset token` 자리):
```bash
# 비밀을 담는 셸 이름은 처음 쓰기 전에 지운다: 부르는 쪽이 같은 이름을 export 했어도 자식 환경에 가지 않게
unset token key t k old_t old_k rest line
# 비밀은 셸 변수로만 들고 자식 프로세스(cp·git·sudo·python)에는 넘기지 않는다. LLM 스위치(비밀 아님)도 같이 걷는다
token=${LV_GITHUB_TOKEN:-}; key=${LV_ANTHROPIC_API_KEY:-}; llm=${LV_LLM_ENABLED:-off}
unset LV_GITHUB_TOKEN LV_ANTHROPIC_API_KEY LV_LLM_ENABLED
```
    토큰처럼 `key`의 앞뒤 공백을 걷고 형식을 본다. 실패 글: `STAGING_LV_ANTHROPIC_API_KEY 형식이 Anthropic 키(sk-ant-…, 영문·숫자·-·_)가 아닙니다(값은 찍지 않음) — 서비스는 그대로`. 그다음 `case "$llm" in on|off) ;; *) echo "STAGING_LV_LLM 은 on 또는 off 여야 합니다(비우면 off) — 서비스는 그대로" >&2; exit 2 ;; esac`. `backend_url=http://127.0.0.1:18081`.
  - `write_env`: 옛 파일은 셸 내장 `while IFS= read -r line || [ -n "$line" ]`로만 읽는다(`LV_GITHUB_TOKEN=`→`old_t`, `ANTHROPIC_API_KEY=`→`old_k`, `LV_LLM_ENABLED=`→버림, 나머지→`rest`). `t=${token:-$old_t}`, `k=${key:-$old_k}`. 새 글을 `printf`로 지금의 임시 파일·`cmp`·`.prev`·`mv` 흐름에 쓴다(토큰 줄·키 줄은 값이 있을 때만, 스위치 줄은 늘). 값은 어떤 외부 명령의 인자·환경에도 넣지 않는다. 1판의 '토큰이 비면 아무것도 쓰지 않음' 갈래는 없앤다(스위치 줄은 늘 쓴다). 환경 파일 줄의 괄호에는 토큰·키의 있음|없음만 넣는다.
  - 판 정리(D3이 더한 고리 포함) 다음, 맨 끝 결과 줄(`$svc 같은 판…` / `$svc → …`) 바로 앞에 `echo "LLM 스위치: $llm"`(R29). `$llm`은 검사를 지난 값이라 `on`·`off`뿐이고, 실패한 배포는 여기까지 오지 않는다.
  - cd.yml 그 단계 `env`에 더한다:
```yaml
          LV_ANTHROPIC_API_KEY: ${{ secrets.STAGING_LV_ANTHROPIC_API_KEY }}   # 비어 있으면 서버의 기존 키를 그대로 둠
          LV_LLM_ENABLED: ${{ vars.STAGING_LV_LLM }}                          # 줄 분류 LLM 스위치(on|off, 비우면 off). 예상 비용 승인 뒤에만 on
```
  - 머리 설명: 비밀 줄을 `(LV_GITHUB_TOKEN·ANTHROPIC_API_KEY·LV_LLM_ENABLED, 소유자만 읽음, 비밀값은 어디에도 찍지 않음)`로, 사용 줄에 `[LV_ANTHROPIC_API_KEY=…] [LV_LLM_ENABLED=on|off]`.
  - README 새 절:
    - **Anthropic 키**: 사용자가 할 일(설계 5.2): Anthropic Console에 이 일 전용 워크스페이스를 만들고 지출 한도 $10, 자동 충전 꺼짐을 확인한다. 그 키를 `gh secret set STAGING_LV_ANTHROPIC_API_KEY --repo ldm310/Capstone1-Career`(값은 물을 때 붙여 넣음)로 넣는다. 다음 작업자 배포 때 서버 파일에 들어간다(바로 넣으려면 '작업자 다시 배포'). 키를 미리 넣어도 스위치가 `on`이 아니면 부르지 않는다(R2). 그만 쓰기: 먼저 스위치를 끈다. 키까지 치우려면 Secret을 지우고(`gh secret delete …`) EC2에서 `sed -i '/^ANTHROPIC_API_KEY=/d' ~/career-data-staging/lv-worker.env && sudo systemctl restart career-lv-worker-staging`, Console에서 키를 폐기한다. 서버의 $10 누계 상한은 두 번째 안전장치다. Claude는 키를 보지 않는다.
    - **LLM 스위치**: Actions 변수(비밀 아님) `STAGING_LV_LLM`. 기본(없음) = 꺼짐. 켜기 `gh variable set STAGING_LV_LLM --body on --repo ldm310/Capstone1-Career` 뒤 '작업자 다시 배포'(배포가 환경 파일의 `LV_LLM_ENABLED`를 바꾸고 작업자를 다시 켠다). 배포 로그의 `LLM 스위치: on|off` 줄로 확인한다. 끄기 `--body off` 뒤 같은 절차. 값은 `on`·`off`만이다. 예상 비용을 사용자가 승인한 뒤에만 켠다. 서버 파일에서 손으로 바꾼 값은 다음 배포가 덮는다.
    - **작업자 다시 배포(배포 잡 다시 돌리기, R28·R29)**:
      - 쓰는 때: Secret·변수를 바꾼 뒤 서버에 바로 넣을 때, 공고 줄 매핑을 다시 돌릴 때. 매핑은 작업자가 시작할 때만 돈다(새 공고, LLM을 쓸 수 있게 된 줄(`cause`가 LLM을 쓸 수 없던 원인 중 하나인 줄: `llm_off`·`no_key`·`no_sdk`·`cap_reached`·`key_rejected`), 시도가 3번 안 된 `failed` 줄. CONTRACT '작업자 실행').
      - 명령(레포 쓰기 권한이 있는 사람): develop의 최신 CD 실행에서 `staging-lv-worker` 잡만 다시 돌린다. 끝난 실행이어야 하고, 그 잡이 건너뜀(skipped)이 아니어야 한다.
```
run=$(gh run list --repo ldm310/Capstone1-Career --workflow CD --branch develop --limit 1 --json databaseId --jq '.[0].databaseId')
job=$(gh run view "$run" --repo ldm310/Capstone1-Career --json jobs --jq '.jobs[] | select(.name == "staging-lv-worker") | .databaseId')
gh run rerun "$run" --repo ldm310/Capstone1-Career --job "$job"
gh run watch "$run" --repo ldm310/Capstone1-Career --exit-status
```
      - 다시 돈 잡의 로그에서 `LLM 스위치: on|off` 줄을 본다(키는 로그에 없다). 같은 커밋을 다시 배포하므로 판은 그대로 두고 서비스만 다시 켠다. 하던 분석은 `작업자가 다시 시작되어 중단됐습니다. 다시 요청해 주세요.`로 닫힌다.
      - 다시 돈 잡이 변수의 옛 값을 보이거나 최신 실행의 `staging-lv-worker`가 건너뜀이면: `lv-stat/service/` 아래 문서만 바꾼 커밋(예: `CONTRACT.md` 한 줄)을 develop에 합친다. 작업자 경로 필터가 새 작업자 배포를 부른다.
      - 손으로 CD 돌리기(`workflow_dispatch`)는 쓰지 않는다: 기본 브랜치(main)에 있는 워크플로만 그렇게 돌릴 수 있고, main(운영)은 손대지 않는다.
    - **서버에서 매핑만 손으로 돌리기(서버에 들어갈 수 있는 사람, R28)**: 보통은 `sudo systemctl restart career-lv-worker-staging`이면 된다(시작 매핑이 작업자 유닛의 한도 안에서 돈다). CLI `--map-postings [--retry-failed]`(뜻은 CONTRACT '작업자 실행', A10)를 직접 돌릴 때는 작업자를 먼저 멈춘다. 까닭은 메모리다: 작업자(512MB 묶음)와 매핑을 같이 돌리면 서버의 사용 가능 751MB를 넘을 수 있다. 러너와 같은 계정으로 들어와 작업자 유닛과 같은 한도·환경 파일로 돌리고, 끝나면 다시 켠다.
```
sudo systemctl stop career-lv-worker-staging
sudo systemd-run --unit=career-lv-map-staging --uid="$(id -un)" --wait --collect \
  -p WorkingDirectory="$HOME/lv-stat/staging/current" -p EnvironmentFile=-"$HOME/career-data-staging/lv-worker.env" \
  -p UnsetEnvironment=LV_GITHUB_TOKEN -p Environment=LANG=C.UTF-8 -p Environment=LV_BACKEND_URL=http://127.0.0.1:18081 \
  -p Nice=10 -p IOSchedulingClass=idle -p CPUQuota=100% -p MemoryHigh=400M -p MemoryMax=512M -p UMask=0077 \
  "$HOME/lv-stat/staging/current/venv/bin/python3" -I -u "$HOME/lv-stat/staging/current/service/worker.py" \
  --data-dir "$HOME/career-data-staging/lv-stat" --map-postings
sudo systemctl start career-lv-worker-staging
```
      venv가 없는 판(`current/venv/.lv-ready` 없음)이면 python3 자리에 시스템 `python3`를 쓴다(그때는 LLM 없이 규칙만). 매핑 로그는 `journalctl -u career-lv-map-staging -n 50 --no-pager`. 한도 값은 작업자 유닛(`deploy_worker.sh`의 유닛 글)과 같게 둔다.
  - README '토큰 파일' 줄을 '작업자 환경 파일(토큰·키·LLM 스위치, 소유자만 읽음)'로. '## GitHub 토큰' 절의 '다음 develop 배포 때 서버 파일에 들어간다. 바로 넣으려면 Actions에서 CD를 develop으로 손으로 돌린다(workflow_dispatch).'를 '다음 작업자 배포 때 서버 파일에 들어간다. 바로 넣으려면 아래 '작업자 다시 배포'를 한다.'로.
  - CONTRACT `## 작업자 실행` '환경 변수' 줄(A10이 적은 줄과 합쳐 같은 이름을 두 번 적지 않는다): `LV_GITHUB_TOKEN`, `ANTHROPIC_API_KEY`(줄 분류 LLM만 씀), `LV_LLM_ENABLED`(`on`일 때만 LLM을 부름, 그 밖은 규칙만), `LV_BACKEND_URL`(유닛이 `http://127.0.0.1:18081`을 줌). 앞의 셋은 환경 파일에서 systemd가 넣고 비밀값은 로그에 찍지 않는다.
  - 루트 README '관리자 설정' Secrets 항목: `STAGING_LV_ANTHROPIC_API_KEY`(선택, 줄 분류 LLM 전용 워크스페이스 키)와 Variables `STAGING_LV_LLM`(선택, 기본 꺼짐, 예상 비용 승인 뒤에만 `on`) 두 줄([deploy/lv-stat/README.md] 링크).
- [ ] **Step 4: 실행, PASS 확인.** 3.12와 3.10에서 모두 OK.
- [ ] **Step 5: commit.** `git add deploy/lv-stat/deploy_worker.sh deploy/lv-stat/tests/test_deploy_worker.py deploy/lv-stat/tests/test_workflow_wiring.py .github/workflows/cd.yml deploy/lv-stat/README.md lv-stat/service/CONTRACT.md README.md && git commit -m "feat(deploy): Anthropic 키 Secret과 LLM 스위치 변수를 작업자 환경 파일에, 백엔드 주소를 작업자 유닛에 넣고 배포 로그에 스위치 상태를 찍음" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 40 (D7): CI lv-stat 잡이 LLM venv를 해시 고정으로 만들고 LLM 시험을 돌림(0개·건너뜀이면 실패)

**Files:**
- Modify: `.github/workflows/ci.yml`: `lv-stat` 잡
- Modify: `deploy/lv-stat/tests/test_workflow_wiring.py`(import `subprocess`·`tempfile`, 시험 3개), `deploy/lv-stat/README.md`('시험')

**Interfaces:**
- Consumes: A11의 `lv-stat/service/requirements-llm.lock`(cp310·cp312 × manylinux x86_64·macOS arm64 해시)과 `lv-stat/service/tests/test_llm_*.py`(SDK가 없으면 skip, `LV_REQUIRE_LLM=1`이면 실패, R6). D5의 pip 플래그.
- Produces: CI 차례
  - Python 3.10 표준 라이브러리만으로 `discover -s lv-stat/service/tests`(LLM 시험은 건너뜀. 나머지가 표준 라이브러리만 쓰는지 본다).
  - `$RUNNER_TEMP/lv-llm` venv를 배포와 같은 pip 플래그로.
  - `LV_REQUIRE_LLM=1`로 `-p 'test_llm_*.py'`. 하나도 안 돌았거나(`Ran 0`) 건너뜀이 있으면 실패(R6: 빈 통과를 막음).
  - 잡 `timeout-minutes: 15`.

- [ ] **Step 1: 실패하는 시험.**
```python
    def lv_stat_job(self):
        ci = CI.read_text(encoding='utf-8')
        return ci[ci.index('\n  lv-stat:'):]

    def test_lv_stat_ci_builds_the_llm_venv_from_the_lock_and_runs_llm_tests_strictly(self):
        job = self.lv_stat_job()
        self.assertIn("python-version: '3.10'", job)
        self.assertIn('run: python -m unittest discover -s lv-stat/service/tests -v', job)   # 표준 라이브러리만
        self.assertIn('-r lv-stat/service/requirements-llm.lock', job)
        self.assertIn("LV_REQUIRE_LLM: '1'", job)
        self.assertIn("-m unittest discover -s lv-stat/service/tests -p 'test_llm_*.py' -v", job)
        self.assertIn('set -o pipefail', job[job.index('LLM 모듈 시험'):])
        self.assertIn('timeout-minutes: 15', job)

    def test_llm_test_guard_fails_when_no_test_ran_or_any_was_skipped(self):   # R6
        step = self.lv_stat_job()[self.lv_stat_job().index('LLM 모듈 시험'):]
        guards = [l.strip() for l in step.splitlines() if l.strip().startswith(('grep -Eq', 'if grep -Eq'))]
        self.assertEqual(len(guards), 2, guards)
        for log, ok in (('Ran 0 tests in 0.000s\n\nOK\n', False), ('Ran 2 tests in 0.1s\n\nOK (skipped=2)\n', False),
                        ('Ran 3 tests in 0.2s\n\nOK\n', True)):
            with self.subTest(log=log.splitlines()[0]), tempfile.TemporaryDirectory() as d:
                Path(d, 'llm-tests.log').write_text(log)
                r = subprocess.run(['bash', '-c', '\n'.join(guards).replace('$RUNNER_TEMP', d)],
                                   capture_output=True, text=True)
                self.assertEqual(r.returncode == 0, ok, r.stdout)

    def test_ci_and_deploy_install_the_llm_venv_with_the_same_pip_flags(self):
        flag = r'--(isolated|no-input|disable-pip-version-check|require-hashes|only-binary=:all:|no-deps)(?=[\s\\]|$)'
        script = (ROOT / 'deploy/lv-stat/deploy_worker.sh').read_text(encoding='utf-8')
        want = {'isolated', 'no-input', 'disable-pip-version-check', 'require-hashes', 'only-binary=:all:', 'no-deps'}
        self.assertEqual(set(re.findall(flag, self.lv_stat_job())), want)
        self.assertEqual(set(re.findall(flag, script)), want)
```
- [ ] **Step 2: 실행, FAIL 확인.** `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s deploy/lv-stat/tests -p 'test_workflow_wiring.py' -v`. 셋 다 FAIL(lock 줄·단계·CI 쪽 플래그가 없음).
- [ ] **Step 3: 구현.** `lv-stat` 잡(`timeout-minutes: 15`)의 '분석 작업자 시험' 단계를 아래로 바꾼다.
```yaml
      - name: 분석 작업자 시험(lv-stat/service, 표준 라이브러리만 — LLM 시험은 건너뜀)
        run: python -m unittest discover -s lv-stat/service/tests -v
      - name: LLM venv(anthropic, 해시 고정 — 배포와 같은 방식)
        run: |
          python -m venv "$RUNNER_TEMP/lv-llm"
          "$RUNNER_TEMP/lv-llm/bin/python" -I -m pip --isolated install --no-input --disable-pip-version-check \
            --require-hashes --only-binary=:all: --no-deps -r lv-stat/service/requirements-llm.lock
      - name: LLM 모듈 시험(venv — 하나도 안 돌거나 건너뛰면 실패)
        env:
          LV_REQUIRE_LLM: '1'
        run: |
          set -o pipefail
          "$RUNNER_TEMP/lv-llm/bin/python" -m unittest discover -s lv-stat/service/tests -p 'test_llm_*.py' -v 2>&1 | tee "$RUNNER_TEMP/llm-tests.log"
          grep -Eq '^Ran [1-9][0-9]* tests? in ' "$RUNNER_TEMP/llm-tests.log" || { echo '::error::LLM 시험(test_llm_*.py)이 하나도 돌지 않았습니다'; exit 1; }
          if grep -Eq '^(OK|FAILED) \(.*skipped=' "$RUNNER_TEMP/llm-tests.log"; then echo '::error::LLM 시험이 건너뛰어졌습니다(LV_REQUIRE_LLM=1)'; exit 1; fi
```
  README '시험'에 LLM 시험을 로컬에서 돌리는 법(Step 4 명령)과 0개·건너뜀이면 실패라는 것을 적는다.
- [ ] **Step 4: 실행, PASS 확인.** 글 시험: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s deploy/lv-stat/tests -v`. CI 단계를 로컬에서(`$SCRATCH` = 이 세션의 scratchpad, lock에 macOS arm64 cp310·cp312 wheel이 있어야 함):
```
for v in 3.10 3.12; do py=$(uv python find $v) && "$py" -m venv "$SCRATCH/lv-llm$v" && "$SCRATCH/lv-llm$v/bin/python" -I -m pip --isolated install --no-input --disable-pip-version-check --require-hashes --only-binary=:all: --no-deps -r lv-stat/service/requirements-llm.lock && LV_REQUIRE_LLM=1 "$SCRATCH/lv-llm$v/bin/python" -m unittest discover -s lv-stat/service/tests -p 'test_llm_*.py' -v 2>&1 | tail -3; done
```
  둘 다 `Ran N tests`(N ≥ 1)와 건너뜀 없는 `OK`여야 한다. plain 3.10(`discover -s lv-stat/service/tests -v`)은 LLM 시험이 skipped로 나오며 OK여야 한다.
- [ ] **Step 5: commit.** `git add .github/workflows/ci.yml deploy/lv-stat/tests/test_workflow_wiring.py deploy/lv-stat/README.md && git commit -m "feat(deploy): CI lv-stat 잡이 LLM venv를 해시 고정으로 만들고 LLM 시험을 0개·건너뜀 없이 돌림" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`


### Task 41 (D8): 최종 확인: 브랜치 전체 검토, 로컬 통합, 병합, 스테이징(LLM 끄고 매핑, 멈춤, LLM 단계, 화면, 경쟁자), 보고

기본으로 코드 파일은 없다. 지적이 나오면 그 고침은 시험 먼저로 따로 커밋한다. `$SCRATCH` = 이 세션의 scratchpad다. 합성 백엔드, Playwright 스크립트, 스크린샷, 시험 회원 로그인 정보, OSS 계정 이름은 모두 `$SCRATCH`에만 두고 커밋하지 않는다. 공고 글이 보이는 스크린샷은 scratchpad 밖으로 옮기지 않는다(공개 페이지·artifact 금지). 통과 여부는 사용자가 정한다. 아래 소단계 이름에는 Task ID와 겹치지 않게 `D8-`를 붙인다(`D8-A1` … `D8-H`, R45). `D7`·`A9`처럼 `D8-` 없이 쓴 이름은 Task다.

**작업자 다시 켜기(R28·R29).** 매핑은 작업자가 시작할 때만 돈다. 시작마다 새 공고, LLM을 쓸 수 있게 되면 `cause`가 LLM을 쓸 수 없던 원인 중 하나인 줄(A9의 UNAVAILABLE 묶음: `llm_off`·`no_key`·`no_sdk`·`cap_reached`·`key_rejected`), 시도가 3번 안 된 `failed` 줄(줄 기록 `attempts`)을 다시 한다. 손 GitHub 워크플로(`workflow_dispatch`)는 쓰지 않는다. 아래에서 '작업자 다시 켜기'는 이 절차다(명령은 D6 README '작업자 다시 배포'와 같다).
- ① 고르기: `gh run list --repo ldm310/Capstone1-Career --workflow CD --branch develop --limit 1 --json databaseId,headSha,status`. 끝난 실행(`completed`)이고 `headSha`가 `git fetch origin && git rev-parse origin/develop`과 같아야 한다. `gh run view <run-id> --repo ldm310/Capstone1-Career --json jobs --jq '.jobs[] | select(.name == "staging-lv-worker") | {databaseId, conclusion}'`의 `conclusion`이 `skipped`가 아니어야 한다. 하나라도 아니면 ③.
- ② 다시 돌리기: `gh run rerun <run-id> --repo ldm310/Capstone1-Career --job <databaseId>` 뒤 `gh run watch <run-id> --repo ldm310/Capstone1-Career --exit-status`. 다시 돈 잡의 id를 ①의 `--json jobs`로 다시 읽고 `gh run view --repo ldm310/Capstone1-Career --job <새 id> --log | grep -E 'LLM 스위치:|작업자 환경 파일|LLM venv|career-lv-worker-staging'`의 줄을 보고서에 옮긴다. 잡이 성공하고 `LLM 스위치:` 줄이 바라는 값이어야 한다(키 값은 로그에 없다). T = 그 잡의 `startedAt`.
- ③ 새 배포(②가 변수의 옛 값을 보이거나 ①이 맞지 않을 때): `lv-stat/service/CONTRACT.md` `## 작업자 실행`의 환경 변수 줄(D6) 뒤에 '스테이징 LLM 스위치: <on|off>(<날짜>)' 한 줄을 적거나 고치는 문서만의 커밋(`docs(lv-stat): 스테이징 LLM 스위치 상태를 적음` + 끝줄 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`)을 `feature/lv-stat`에 만들고, D8-B2–D8-B5와 같은 절차(push, PR(제목은 커밋 제목, 본문 끝줄은 D8-B2와 같음), CI, 병합, CD)로 develop에 넣는다. 작업자 경로 필터(D4)가 `lv-stat/service/`를 보므로 새 작업자 배포가 돈다. 그 잡 로그의 `LLM 스위치:` 줄을 본다. T = 그 잡의 시작 시각. 그래도 바라는 값이 아니면 멈추고 알린다.
- 다시 켜면 하던 분석은 `작업자가 다시 시작되어 중단됐습니다. 다시 요청해 주세요.`로 닫힌다. 시험 회원의 분석이 돌고 있으면 끝난 뒤에 한다.

**D8-A. 합치기 전(로컬)**
- [ ] **D8-A1 브랜치 전체 검토.** superpowers:requesting-code-review로 `git diff origin/develop...HEAD`를 세 갈래로: 작업자(`lv-stat/service/`), 웹(`frontend/`), 배포·CI(`deploy/`, `.github/`). 지적은 superpowers:receiving-code-review로 판정하고, 고칠 것은 시험 먼저로 고쳐 커밋한다.
- [ ] **D8-A2 develop 따라잡기.** `git fetch origin && git log --oneline HEAD..origin/develop`. #30·#31 병합 커밋 말고 새 커밋이 있으면 `git merge origin/develop`(충돌은 시험 먼저로) 뒤 D8-A4를 다시 돈다.
- [ ] **D8-A3 공개 레포 점검.** `git diff origin/develop...HEAD`에 없어야 할 것: 비밀값 모양(`ghp_`·`github_pat_`·`sk-ant-api`·`AKIA`·`postgres://`·`PRIVATE KEY`, 시험의 합성 값은 `'ghp_' + …`·`'sk-ant-' + …`처럼 나눠 쓴 꼴만), 공고 글(시험·문서의 줄은 모두 지어낸 것, 스테이징·RDS에서 옮긴 글 없음), 지인 계정·레포 이름(이름 목록은 `$SCRATCH`에서만 읽음).
- [ ] **D8-A4 완료 전 확인**(superpowers:verification-before-completion). 출력을 보고서에 붙인다.
  - `python3 -m unittest discover -s lv-stat/service/tests -v`와 `$(uv python find 3.10) -m unittest discover -s lv-stat/service/tests -v`
  - LLM 시험(3.10·3.12 venv, D7 Step 4 명령, `LV_REQUIRE_LLM=1`): `Ran N tests`(N ≥ 1), 건너뜀 없는 OK
  - `bash -n deploy/lv-stat/deploy_worker.sh && PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s deploy/lv-stat/tests -v`(3.10도)
  - `python3 lv-stat/pipeline/selftest.py`
  - `cd frontend && npm run lint && npm run typecheck && npm run test:api-contract && npm run build`
  - `cd frontend && npx playwright test tests/lv-stat-analysis.spec.ts tests/job-category-comparison.spec.ts tests/analysis-flow.spec.ts`(웹 영역이 더한 e2e 파일 포함)
- [ ] **D8-A5 로컬 통합(진짜 작업자 → 진짜 웹, 합성 공고).**
  - **합성 백엔드**: `$SCRATCH/lv-int/fake_backend.py`(stdlib `http.server`, `127.0.0.1:18181`). 목록 `GET /api/postings?status=진행&page=&size=100`, 상세 `GET /api/postings/{id}`, `GET /api/postings/{id}/skill-categories`(404), `GET /api/skill-categories`. 모양은 `frontend/lib/server/backend-jobs.ts` `BackendPostingDetail`과 분류기 시험의 상세 모양(`analysis.recruitUnits[].items[]{itemId, category, text, requirements[]}`).
  - **합성 공고 세 개**(지어낸 줄만): 9001 백엔드 'Java/Spring 기반 백엔드 개발 경험'(팀 요건 Spring·Java), 'MySQL 등 관계형 DB 설계 경험'(관계 예시), '테스트 코드 작성 경험'. 9002 데이터 'Airflow로 데이터 파이프라인 운영 경험', 'Kafka 기반 실시간 처리 경험', '정보처리기사 자격증'. 9003 백엔드 'AWS 기반 배포 경험', 'LLM 응용 서비스 개발 경험', 'Cursor 등 AI 코딩 도구 활용 경험'.
  - **매핑**(LLM 끔): `env -u ANTHROPIC_API_KEY -u LV_LLM_ENABLED LV_BACKEND_URL=http://127.0.0.1:18181 python3 -I -u lv-stat/service/worker.py --data-dir $SCRATCH/lv-int/data/lv-stat --map-postings`. `lines/report.json`(`llm.calls == 0`, `bySource.llm == 0`, `byCause`, `llm.pendingLines`·`estimateUsd`, `run.complete`)과 `lines/postings.json`의 9001–9003을 본다. `grep -rF '<각 합성 줄>' $SCRATCH/lv-int/data`가 0건, 파일 0600·폴더 0700이어야 한다.
  - **웹**: `cd frontend && CAREER_DATA_DIR=$SCRATCH/lv-int/data CAREER_LV_STAT=on BACKEND_URL=http://127.0.0.1:18181 npx next dev -p 3100 --hostname 127.0.0.1`. 로컬 회원을 가입시키고 /analysis에 `https://github.com/ldm310`을 넣는다.
  - **분석**: `env -u ANTHROPIC_API_KEY -u LV_LLM_ENABLED LV_GITHUB_TOKEN="$(gh auth token)" LV_BACKEND_URL=http://127.0.0.1:18181 python3 -I -u lv-stat/service/worker.py --data-dir $SCRATCH/lv-int/data/lv-stat`(토큰은 환경에만, 찍지 않음). 프로필 `phase2`가 `done`이면 SIGTERM.
  - **스크린샷** `$SCRATCH/shots/local-9001..9003.png`: 공고마다 축이 다르다(Q 줄은 축 없음), 이름 줄은 그 이름의 근거만 쓴다(Kafka 줄은 E만), `GET /api/lv-stat/mapping`이 report.json에서 `mapVersion`·`unknownTeamNames`를 뺀 것과 같다(A9의 더한 칸 포함).

**D8-B. 스테이징 배포**
- [ ] **D8-B1 사전 확인(R2).** `gh variable list --repo ldm310/Capstone1-Career`에서 `STAGING_LV_LLM`이 없거나 `off`여야 한다. `on`이면 **멈추고 사용자에게 묻는다**(예상 비용 승인 전에 LLM을 부르게 됨). `gh secret list --repo ldm310/Capstone1-Career`(이름만)에 `STAGING_LV_ANTHROPIC_API_KEY`가 있는지 적는다(미리 넣어도 된다). 운영 기준 시간: `for i in 1 2 3 4 5; do curl -s -o /dev/null -w '%{time_total}\n' https://15-164-137-78.sslip.io/; done`의 중앙값.
- [ ] **D8-B2 push와 PR.** `git push origin feature/lv-stat`. `gh pr create --base develop --head feature/lv-stat --title "lv-stat: 스테이징 LV 서비스 2판(공고 줄 매핑·기술별 역량·경쟁자 평균)" --body-file $SCRATCH/pr-body.md`. 본문: 바뀐 것, D8-A4 결과, 스테이징 확인 순서, 끝줄 `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
- [ ] **D8-B3 CI.** `gh pr checks <번호> --watch`. 모두 통과(건너뜀 포함). 실패는 시험 먼저로 고쳐 push.
- [ ] **D8-B4 병합.** `gh pr merge <번호> --merge`(1판 #30·#31과 같은 병합 커밋).
- [ ] **D8-B5 CD.** `gh run list --workflow CD --branch develop --limit 1`, `gh run watch <id> --exit-status`. `gh run view <id> --log | grep -E '서버:|디스크\(HOME\)|메모리\(MB\)|LLM venv|LLM 스위치:|작업자 환경 파일|^.*OK$|career-lv-worker-staging →'`의 줄을 보고서에 옮긴다. 기대: `LLM venv: anthropic <판>`(또는 venv 경고), `작업자 환경 파일 …`, `LLM 스위치: off`. 이 실행의 run id와 `staging-lv-worker` 잡 시작 시각 T0를 적는다(`gh run view <id> --json jobs --jq '.jobs[] | select(.name == "staging-lv-worker") | .startedAt'`).
- [ ] **D8-B6 운영 영향.** `curl -s -o /dev/null -w '%{http_code}\n' https://15-164-137-78.sslip.io/api/lv-stat/analysis`와 `…/api/lv-stat/mapping`이 404(운영 스위치 off).

**D8-C. LLM을 끈 채 매핑하고 비용을 예상한 뒤 멈춘다**
- [ ] **D8-C1 시험 회원 M0.** v1 확인 때의 스테이징 시험 회원을 쓴다. 로그인 정보가 없으면 `/sign-in` 회원가입으로 하나 더 만들고 보고에 적는다(설계 3장 '3명을 더'). 로그인 정보는 `$SCRATCH`에만. Playwright 스크립트 `$SCRATCH/staging.mjs`는 `frontend/node_modules/@playwright/test`의 `chromium`.
- [ ] **D8-C2 RF1.** M0에 아직 1판 프로필이 있으면, 다시 분석하기 전에 공고 하나를 찍는다. 깨지지 않고, 카테고리 LV 점수가 나오고, 이름 줄은 '모름'과 '다시 분석' 안내.
- [ ] **D8-C3 매핑이 끝날 때까지(R11).** M0 세션으로 `https://staging.15-164-137-78.sslip.io/api/lv-stat/mapping`을 2분마다 읽는다. **끝** = `run.finishedAt`이 T0보다 늦고 `run.complete`가 참(옛 실행을 잘못 보지 않게 `run.startedAt`도 T0보다 늦어야 한다). report가 null이거나 옛 실행이면 계속 읽는다. 「Claude 임시값」 90분(A9 상한 60분 + 여유)이 지나도 끝나지 않으면 멈추고 보고한다.
  - `run.complete`가 거짓으로 끝났으면 `postingsPending`·`postingsFailed`·`listComplete`를 적고 '작업자 다시 켜기'로 이어 돌린다(R28: 매핑은 시작 때만 돈다. 바라는 값 `LLM 스위치: off`). 그 T로 같은 방법으로 기다린다. 다시 켜도 `postingsPending`이 줄지 않으면 멈추고 보고한다.
  - `postings`·`lines`·`byStatus`·`bySource`·`byCategory`·`topNames`·`byCause`를 적고, `llm.calls == 0`인지 본다(RF4: LLM을 쓸 수 없는 줄은 원인과 함께 남고 점검에 보인다).
- [ ] **D8-C4 RF3과 운영 시간.** 시작 매핑이 도는 동안 M0로 `https://github.com/ldm310` 분석을 요청한다. `stage`가 '대기'를 벗어날 때까지 걸린 시간을 적는다. 운영 첫 화면 시간도 D8-B1과 같게 재어 비교한다. 두 배를 넘게 느려지면 바로 보고한다.
- [ ] **D8-C5 비용 예상(R1, R11).**
  - 숫자는 report에서 읽는다: `llm.pendingLines`(원인이 있는 줄 = LLM을 기다리는 줄), `llm.estimateUsd`(A9가 A7의 두 모델 규칙으로 낸 추정. 「Claude 임시값」 상수 기반이라 실제와 다를 수 있다), `llm.usd`(지금까지 쓴 돈, 처음엔 0).
  - 모델별 몫: 두 모델 규칙에서 Sonnet이 먼저 쓰이므로 Sonnet 몫 ≈ min(`estimateUsd`, 5 − `usd`), Haiku 몫 = 나머지.
  - 가격: 부르기 직전에 claude-api 스킬 표로 다시 본다(2026-11-03 기준 `claude-sonnet-5-5` $2.00/$10.00, `claude-haiku-5-5` $0.10/$0.50, Haiku는 100K 토큰 넘는 프롬프트 $0.50/$2.50). 다르면 그 값으로 다시 셈하고 A7 값표를 고칠지 알린다.
  - 최악: 재시도·긴 답으로 추정보다 늘 수 있지만 서버 누계 상한 $10(그중 Sonnet $5)과 전용 워크스페이스 한도 $10이 막는다.
- [ ] **D8-C6 멈추고 사용자에게 알린다(STOP).** 짧은 한국어로:
  - 배포 줄(D8-B5), LLM 끈 매핑 숫자, 예상 금액(Sonnet 몫 · Haiku 몫 · 합, 위 식과 가격).
  - 할 일:
    - ① Console에 이 일 전용 워크스페이스, 지출 한도 $10, 자동 충전 끔
    - ② 그 키를 `gh secret set STAGING_LV_ANTHROPIC_API_KEY --repo ldm310/Capstone1-Career`로 넣기(이미 넣었으면 그대로. 스위치가 꺼져 있으면 부르지 않는다)
    - ③ D8-B5에 venv 경고가 있었으면 EC2에서 `sudo apt-get install -y python3.12-venv`
    - ④ 관리자 목록을 어떻게 볼지: 사용자가 ADMIN 계정으로 열지, 시험 회원에게 관리자 초대를 줄지
    - ⑤ (R22) EC2가 버스트형(T 계열) 인스턴스인지, 그렇다면 크레딧 방식(standard/unlimited)이 무엇인지 콘솔에서 봐 달라. standard면 작업자의 `CPUQuota`만 낮춘다(다른 한도는 그대로. 값은 그때 묻고, 시험 먼저로 deploy_worker.sh 유닛을 고치고 README의 서버용 매핑 명령(D6)의 `CPUQuota`도 같은 값으로 고친다).
    - ⑥ 예상 금액을 승인하는지. 승인은 사용자의 명시적인 답이다(R2). 승인 전에는 Claude가 스위치를 켜지 않는다.
  - 참고: 로컬 메모(루트 CLAUDE.md, git 밖)의 'API LLM은 `claude-haiku-5-5`'(11-27)는 11-28 결정(누계 $5까지 Sonnet, 그 뒤 Haiku, 총 $10) 전 글이다. 고칠지 묻는다(Claude는 고치지 않음).
  - `pendingLines` = 0이면 LLM이 지금은 필요 없다고 알린다.

  **사용자의 답을 기다린다.**

**D8-D. LLM 단계(사용자가 예상 금액을 승인한 뒤)**
- [ ] **D8-D1.** `gh secret list`에 키 이름이 있는지 본다(값은 보지 않음). 없으면 멈추고 알린다(스위치를 켜도 규칙만 돈다, `no_key`). `gh variable set STAGING_LV_LLM --body on --repo ldm310/Capstone1-Career` 뒤 '작업자 다시 켜기'(R29, 바라는 값 `LLM 스위치: on`). 그 잡 로그에 `작업자 환경 파일 …(… Anthropic 키 있음)`과 `LLM venv: anthropic <판>`도 있어야 한다. venv 경고가 그대로면 멈추고 알린다(SDK가 없어 규칙만, `no_sdk`). T1 = 스위치가 on으로 나온 잡의 시작 시각.
- [ ] **D8-D2.** 다시 켜진 작업자의 시작 매핑(A10)이 LLM을 기다리던 줄(`cause`가 A9의 UNAVAILABLE 묶음에 드는 줄)과 시도가 3번 안 된 `failed` 줄을 보낸다(R28). D8-C3과 같은 방법으로 끝을 본다(T = T1).
  - `llm.usd`가 승인한 예상의 2배를 넘으면 스위치를 끄고(`gh variable set STAGING_LV_LLM --body off` 뒤 '작업자 다시 켜기', 바라는 값 `LLM 스위치: off`) 바로 알린다.
  - `llm.capReached`가 참이면 남은 `undecided`를 적는다(RF4). `byCause.key_rejected` > 0이면 멈추고 알린다(키·워크스페이스 문제).
  - `run.complete`가 거짓이면 D8-C3처럼 '작업자 다시 켜기'로 이어 돌린다.
  - `byStatus.failed` > 0이면: 작업자를 다시 켤 때마다 시도가 3번 안 된 failed 줄이 다시 간다(R28). `llm.usd + llm.estimateUsd`(A9가 다시 보낼 failed 줄을 추정에 넣지 않으면 그 줄 수만큼 같은 식으로 더함)가 승인한 금액 안일 때만 '작업자 다시 켜기'를 한 번 더 한다. 넘으면 멈추고 묻는다. 3번을 다 쓴 failed 줄은 보고한다.
  - 실행이 다 끝나면 `llm.cacheReadTokens > 0`인지(프롬프트 캐시가 듣는지, R32)와 `llm.timeouts`(답 없이 클라이언트 시간 초과로 끝난 호출 수. 있으면 그 호출마다 상한 금액이 `llm.usd`에 들어 있다, R31)를 적는다(R44). 모델별 값은 `llm.byModel`의 같은 칸이다. D8-G 보고에 넣는다.

**D8-E. 숫자와 화면**
- [ ] **D8-E1 점검 숫자.** 매핑률 = mapped ÷ (lines − excluded_qsh − excluded_none), 뺀 줄 수는 따로. undecided·failed, 출처별(`team`·`rule`·`llm`), 카테고리별, 자주 나온 이름 20개, 이유별 수(`byCause`), 공고 상세 실패·남은 공고. LLM 줄 'LLM n번(Sonnet a · Haiku b) · $x / $10'(C10 화면)과 `llm.byModel`을 D8-C5 예상과 비교한다. 사용자에게 Console 워크스페이스 사용액과 맞춰 봐 달라고 한다.
- [ ] **D8-E2 관리자 목록.** '카테고리 변수에 해당하지 못함'·못 정한 줄·실패한 줄 목록을 D8-C6 ④의 답대로 연다. 스크린샷은 `$SCRATCH`에만(공고 글). 줄 분류 정확도는 N/A다. Claude가 본 줄은 'Claude 판정(사람 판정 아님)'으로만 적는다.
- [ ] **D8-E3 공고별 레이더.** M0(ldm310, 2판 프로필, `phase2` done)로 줄 구성이 다른 공고 5개를 찍는다(`$SCRATCH/shots/staging-1..5.png`. 예: Spring 백엔드, Airflow·Spark 데이터 엔지니어, AWS·Docker 배포, LLM·AI, React가 섞인 공고). 볼 것: 축이 그 공고 줄의 카테고리뿐(Q·S·H 없음), 같은 사람인데 공고마다 값이 다름, 이름 줄은 그 이름의 근거만, 잴 수 없는 이름은 0이 아니라 '모름 n줄'(RF2), 라벨 줄 `2단계 규칙 · LLM 보충 끔 · 제안 기준 · 본인 확인 안 됨`이 그대로, /analysis 칸에 경쟁자 안내 한 줄.

**D8-F. 경쟁자(설계 3장 '확인 방법')** — '작업자 다시 켜기'를 하지 않는 동안 한다(다시 켜면 하던 분석이 중단된다).
- [ ] **D8-F1 시험 회원 가입.** M1–M3을 `/sign-in` 회원가입으로(`example.com` 합성 이메일, 비밀번호는 `$SCRATCH`에만). 각자 잘 알려진 공개 OSS 개인 계정 하나를 분석한다(`phase2` done까지). OSS 계정 이름은 레포·문서·커밋·PR에 쓰지 않는다. `$SCRATCH`와 대화에만 쓰고, 보고에서는 OSS-1..3으로 부른다.
- [ ] **D8-F2 공고 P 고르기.** M0–M3 모두 그 공고의 모든 축에 값이 있는 공고(각자의 `/api/jobs/my-levels` `axes`에 모름 축이 없음). 고르기 전에 M0가 본 P의 `reference`가 null이어야 한다.
- [ ] **D8-F3 두 명 비교.** M1·M2가 P를 ★한다. M0 화면은 파란 선이 없고 '경쟁자가 3명 이상이면 비교선이 보입니다'. 답은 `reference: null`이고 인원 수가 없어야 한다(RF5). 실제 회원의 ★ 때문에 선이 보이면 '판정 안 됨'.
- [ ] **D8-F4 세 명 비교.** M3도 ★한다. M0 화면에 파란 선과 '경쟁자 평균(3명) · 본인 확인 안 됨'. 답은 `reference = {kind: "SAVED_MEMBERS", count: 3, axes: {…정수}}`. 답 JSON 전체에 M1–M3의 회원 id·이메일·GitHub 아이디·개별 축 값이 없어야 한다(RF5). M1 화면도 경쟁자 3명(M0·M2·M3).
- [ ] **D8-F5 별 풀기.** M0–M3 모두 ★를 푼다. 파란 선이 사라지고 `reference: null`.

**D8-G. 보고(STOP)**
- [ ] 짧은 한국어 보고: D8-A4 결과와 D8-B5 줄, 운영 영향(D8-B6, 시간 비교), D8-E1 숫자, LLM 비용(예상과 실제, 모델별, D8-D2의 캐시 읽기·시간 초과), 스크린샷 경로, 스테이징 화면 주소, D8-F 결과, RF1–RF5에서 본 것, O·B 모름 정책(1판 '남은 일': M0와 OSS 셋의 B·O `lv`·`unknown`과 B가 판정 불가(null)가 된 경우를 숫자로), D8-C6 ⑤의 답과 CPUQuota를 바꿨는지, 남은 문제, 「제안」 LLM 스위치를 끌지(켜 두면 작업자가 시작할 때마다(배포 등) 시작 매핑이 새 공고의 남은 줄과 시도가 남은 failed 줄을 LLM에 보낸다. 새 공고 반영은 개발 뒤 정하기로 했다, 설계 6장. 답 전에는 그대로 두고 누계 상한이 막는다), "통과 여부는 사용자가 정한다".

  **사용자의 결정을 기다린다.** 고칠 것은 스테이징에서 고친다. 같은 절차(시험 먼저, 검토, PR, 병합)로 한다. 병합하면 CD가 바뀐 파트만 다시 배포한다(D4 필터).

**D8-H. 결정 뒤 문서**
- [ ] 사용자 결정과 남은 「미정」을 `lv-stat/CLAUDE.md`에, 숫자만(공고 글·OSS 이름 없이) 이 계획 끝 '진행 기록'에 적는다. `git add lv-stat/CLAUDE.md lv-stat/docs/superpowers/plans/2026-11-28-lv-posting-mapping.md && git commit -m "docs(lv-stat): 2판 스테이징 확인 결과와 미정을 적음" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`. 그다음 push, PR, CI, 병합. D4 필터 덕분에 문서만 바뀌면 작업자는 다시 켜지지 않는다.


---

## 부록: 영역별 약속 추가(CONTRACT ADDITIONS)


### A. 분류기

## CONTRACT ADDITIONS

**C1 더한 것 (defs/techs.json, `defs.py`)**
- 머리 칸 `source: {seedSha256, lvDictSha256}`(sha256 16진수). techs.json은 `lv-stat/service/defs_build.py`가 만든다. 손으로 고치지 않고, 생성기 표를 고친 뒤 `DICT_VERSION`을 올려 다시 만든다. 다른 영역(B)이 `detect`·잴 수 있는지를 바꿀 때도 그 생성기의 `DETECT_EXTRA`·`UNDETECTABLE`을 고친다.
- techs[]에 더한 칸:

  | 칸 | 모양 | 뜻 |
  |---|---|---|
  | `qsh` | bool | Q·S·H 기술(Jest·JUnit 등, categories []) |
  | `noScan` | [글] | 찾기에는 쓰고 줄 글 훑기에는 쓰지 않는 이름·별칭(Lambda·YouTube·Boundary·Render) |
  | `caseSensitive` | [글] | 대소문자를 가려 훑는 글(Cursor) |

  `len ≤ 2`이고 ASCII 글자가 있는 글은 따로 적지 않아도 대소문자를 가린다.
- `detect` 글의 꼴(이 표가 유일한 꼴이다. B7·B8이 그대로 읽는다. 생태계는 접두어로 고른다):

  | 칸 | 꼴 | 맞는 것 |
  |---|---|---|
  | deps | `npm:<이름>` | package.json 의존성 이름과 같음. 끝이 `/`·`*`이면 그 앞으로 시작 |
  | deps | `pypi:<PEP 503 이름>` | requirements·pyproject·Pipfile·setup.py 이름을 PEP 503으로 바꿔 같음 |
  | deps | `maven:<group>:<artifact>`, `maven:<group>:*` | pom.xml·build.gradle(.kts)의 `group:artifact`. `*`이면 그 group 전부 |
  | deps | `pub:<패키지>` | pubspec.yaml의 의존성 이름(Dart·Flutter) |
  | deps | `go:<모듈 경로>` | go.mod require 경로와 같거나 `경로/`로 시작 |
  | imports | `java:<패키지>` | Java·Kotlin import가 같거나 `패키지.`로 시작 |
  | imports | `py:<모듈>` | Python import가 같거나 `모듈.`로 시작 |
  | imports | `js:<모듈>` | JS·TS import·require가 같거나 `모듈/`로 시작. 끝이 `/`·`*`이면 그 앞으로 시작 |
  | imports | `pub:<패키지>` | Dart `import 'package:<패키지>/…'` |
  | imports | `go:<경로>` | Go import가 같거나 `경로/`로 시작 |
  | files | glob | 레포 상대 경로에 fnmatch(`*`는 `/`도 넘음). `/`로 시작하지 않음 |
  | configs | 소문자 글 조각 | 설정·워크플로 파일의 내 줄을 소문자로 바꿔 그 글이 들어 있음 |

  `detectable` 규칙: categories가 있고, kind가 `ai_tool`이 아니고, (kind `language`이거나 detect가 비지 않고), `UNDETECTABLE`에 없을 때만 참이다.
- O 이름(배포 대상)의 detect는 '잴 수 있는지'와 근거 설명용이다. 작업자는 O 이름을 배포 근거(B5 providers)로만 붙인다. O와 다른 카테고리를 함께 가진 이름(S3: O B)의 detect에는 다른 카테고리의 SDK 근거만 있다.
- Firebase는 이름 둘이다(R30). `Firebase`(kind baas, categories D F)는 SDK(Firestore·인증 등) 근거로 잰다. `Firebase Hosting`(kind serverless, categories O, 별칭 Firebase 호스팅·파이어베이스 호스팅)은 firebase.json의 hosting·functions와 `firebase deploy`(B5 `paas.firebase`)로 잰다. 'Firebase'만 적힌 줄은 D·F 축만 받고 O 축은 없다.
- B5가 내는 배포 대상 이름(AWS·ECS·Lambda·S3·Elastic Beanstalk·CloudFormation·GCP·Azure·Vercel·Netlify·Fly.io·Railway·Render·Heroku·Firebase Hosting·Cloudflare·Serverless Framework·Kubernetes·Helm·ArgoCD·Terraform·Pulumi·AWS CDK·Ansible·Dokku·CapRover·Koyeb·DigitalOcean·Amplify·App Runner, 그리고 GitHub Actions·Docker)은 모두 정의의 정규 이름이고 O를 갖고 잴 수 있다(A4 시험). B5는 `paas.firebase`에서 `Firebase`가 아니라 `Firebase Hosting`을, `cdk deploy`에서 `AWS CDK`를 낸다.
- kind 이름 30개: `language backend_framework frontend_framework mobile_framework markup orm rdbms nosql mq data_tool data_platform cloud container serverless baas iac ci api auth was realtime_tech external_api ml_framework llm_framework llm_api llm_serving vector_db ml_technique ai_tool other`. categories가 빈 기술은 늘 `other`다. 정규 이름은 `OpenAI`다(`OpenAI API`는 별칭).
- `branches[]`는 12줄이다. 이름은 11개이고, `external`은 B 줄(기본, 먼저)과 F 줄이 있다. `Defs.branch_default(name)`는 첫 줄이다.
- `capabilities[]`에 더한 칸:

  | 칸 | 모양 | 뜻 |
  |---|---|---|
  | `kind` | 이름 \| null | 이름 없이 능력만 나온 요건이 가리키는 종류 |
  | `qsh` | bool | |
  | `aiTool` | bool | |
  | `apply` | [카테고리] | 기술 없이 능력만 나온 요건에 붙일 카테고리. 부록 A categories와 다를 수 있음(48 → B만, 26·7 → []) |
  | `when` | [{words, apply, qsh, ask}] | 줄 글로 고르는 조건. 첫째로 맞는 것을 씀. ask면 LLM이 고르고, 부를 수 없으면 그 줄의 apply가 대체 답(5·20·48 화면 말 → [F]) |
  | `words` | [글] | 능력 이름 + 팀 별칭 − 불용어 − 다른 표의 말. 팀 요건이 없는 줄만 씀 |
- `exclusions.conflict_words`를 더했다. 자격증 말이다. 카테고리와 같이 나오면 LLM에 보내고, 혼자면 none 신호다.
- 말(phrase)의 규칙
  - 한 말은 한 주인만 갖는다(`norm` 기준). 앞서는 차례는 기술 > 종류 > 갈래 > 뺄 말 > 능력이다.
  - 경계는 ASCII 영문·숫자 끝에만 붙는다. 한글 끝에는 경계가 없다. 긴 말 뒤의 판 숫자는 허용한다.
  - 훑기 전에 NFKC를 하고 공백을 줄인다.
- `Defs` API(B가 씀): `load(path=None)`(None이면 부를 때의 DEFAULT_PATH), `validate(data) -> list`, `.dict_version`, `.techs[name]`, `.kinds[name]`, `.canonical(name)`, `.detectable_names(code)`, `.languages()`, `.categories_of(names)`
- 검사를 지나는 가장 작은 정의(B의 MINI용): 위 칸 `dictVersion`(`YYYY-MM-DD.N`, 예 `2026-11-28.99`)·`techs`·`kinds`·`branches`·`capabilities`·`exclusions`(`source`는 없어도 됨). 기술 줄마다 9칸 모두. 기술이 쓰는 kind마다 kinds 줄이 있고 `members`는 그 kind를 가진 기술 이름의 정렬. branches에 BRANCHES 11개 이름이 모두 있고 줄마다 words·evidence. `capabilities`는 `[]`, exclusions의 세 목록은 비어도 된다. detect는 위 꼴.
- 모든 카테고리 목록은 CODES 차례(L O B E D F A)로 쓴다.

**C2 더한 것 (lines/)**
- `lineKey`의 정확한 정의
  1. NFC
  2. Unicode White_Space 25자의 묶음 → 한 칸. 25자는 U+0009–000D, 0020, 0085, 00A0, 1680, 2000–200A, 2028, 2029, 202F, 205F, 3000이다.
  3. 앞뒤의 U+0000–U+0020을 지운다.
  4. UTF-8로 바꾸고 sha256 16진수로 낸다. 빈 글이면 키가 없다(그 줄은 뺀다).

  백엔드 `SkillCategoryService.fingerprint`와 같다. 웹(C9)은 JS `trim()`·`\s`·Python `isspace()` 목록을 쓰지 않고 이 25자와 U+0000–0020을 이스케이프(`\u{XXXX}`·`\xHH`, u 깃발)로 적은 정규식을 쓴다(정규식 리터럴 안에 날 U+2028을 넣으면 SyntaxError). 시험 값은 이 표 하나다(A2 `VECTORS`, A9 CONTRACT 절, C9는 'A2/A9 표를 따른다'). 표는 19행이다. 특수 글자는 모두 Python 이스케이프(`\xHH`·`\U0000XXXX`)이고, JS(C9)에서는 같은 글자를 `\u{XXXX}`·`\xHH`로 쓴다:

  | 줄 글(Python 이스케이프) | lineKey |
  |---|---|
  | `"Java 기반 백엔드 개발 경험"`, `"  Java\t기반 백엔드\n\n개발\U00003000경험 "` | `50a54246292e40ad9fca77c2d7748134717ce14f6f1003227c15260b2c8abbec` |
  | `"자바 개발 경험"`(NFD여도 같음) | `8e31ace2b569f18190366142dccff1840545faa2429612b6bd7e3ef9ee4684fd` |
  | `" Java\U00003000/\t Spring\n경험 "`, `"Java / Spring 경험"`의 NFD | `d8218eaac94dee969a01d960cdc353781257a1b7d5af9d992cf49f43bb6ecc35` |
  | `"a b"`, `"a\x85b"`, `"a\xa0b"`, `"a\U00002028b"` | `c8687a08aa5d6ed2044328fa6a697ab8e96dc34291e8c2034ae8c38e6fcc6d65` |
  | `"a\x1fb"`(U+001F는 공백이 아님) | `f04cdced9736a69da6103f08a4daaf8c485dd481217d218a1b4993c8c3968e13` |
  | `"\x01Java"`, `"Java"`, `"\xa0Java\U00002028"` | `c1ba60ce13586503a21a05e9ef0bb959f1ba74a1d37bcfcbf5fc6bfb548f684d` |
  | `"a\U0000feffb"`(U+FEFF는 공백이 아님) | `47a12dcb64e9ad8dc2c0819464d72388679ea0da7811edea2acedaf2f13deda7` |
  | `"a\U0000200bb"`(U+200B는 공백이 아님) | `8df62aef5f92e4c30c0c938497f55f60078c361a476e7e0448485194ad79f884` |
  | `"\U0000200bReact 경험"` | `58c557147857973b807b0aac302d55f6eb95fad17dd21d18dcf5317207e595d4` |
  | `"React 경험"` | `842ad8714f9b2f40e34a9830fe83eca54f6ff7d85fd202e0746f82489b6e0d89` |
  | `" \t\n"` | 키 없음 |
- 줄 기록
  - 칸 모음은 정확히 약속 C2의 칸이다(`cause`·`attempts` 포함). 모든 기록에 둘이 있다(cause 없으면 null, attempts 없으면 0). 다른 칸은 쓰지 않는다(쓰기에서 막는다). 칸이 맞지 않는 기록은 작업자가 없는 것으로 보고 다시 분류한다.
  - `source`: `team`(쓸 수 있는 팀 요건 — 기타가 아닌 능력이나 정의에 있는 기술 — 이 있는 줄), `rule`(그 밖에 규칙), `llm`(LLM이 정함).
  - `cause`의 값: `null | llm_off | no_key | no_sdk | cap_reached | key_rejected | api_error | bad_output | refusal`(약속 C2 예의 `cap`은 `cap_reached`다)
    - 앞 다섯(UNAVAILABLE): LLM을 쓸 수 없던 까닭. LLM을 쓸 수 있게 되면 다음 작업자 시작이 다시 보낸다(시도 수와 무관).
    - 뒤 셋(FAILED): 다시 한 뒤의 실패 까닭. 작업자 시작마다 다시 보내되 줄마다 시도 3번(`attempts`)까지다. 서버 손 실행 `--retry-failed`는 3번을 다 쓴 줄도 보낸다.
    - 일관성: `undecided` ⇒ UNAVAILABLE, `failed` ⇒ FAILED, `source: llm` ⇒ null. `failed`·FAILED 원인·`source: llm`이면 attempts ≥ 1. `mapped`·`excluded`에 cause가 있으면 LLM 대신 규칙의 대체 답을 쓴 줄이다. 웹은 그 줄을 버리지 않고 그대로 점수에 쓴다.
  - `attempts`: 이 mapVersion에서 이 줄을 LLM에 보낸 실행 수다(답을 받았거나 FAILED로 끝난 실행만 1씩). 규칙만으로 정한 줄과 UNAVAILABLE로 남은 줄은 늘지 않는다. mapVersion이 바뀌면 0부터 다시 센다. 점수와 무관하다.
  - `relation: "none"`은 팀 관계가 없는 이름(훑기·LLM으로 찾은 이름)에도 쓴다.
  - 언어 이름(kind `language`)은 줄의 모든 카테고리마다 칸이 하나씩 있다(C4 규칙 2의 c ≠ L 언어).
  - kind `ai_tool`은 `kinds`에 쓰지 않고 `aiTool: true`로 쓴다. kind는 `backend_framework`·`frontend_framework`처럼 C1의 30개 이름만 쓴다(`framework`는 없다).
  - 목록 차례: categories는 CODES, names는 (이름, CODES), kinds는 (종류, CODES), branches는 (BRANCHES, CODES)다. `mapped`가 아닌 줄은 categories·names·kinds·branches가 []다.
- `lines/` 폴더의 파일은 `<lineKey>.json`(줄 기록, 이름 `^[0-9a-f]{64}\.json$`), `postings.json`, `report.json`뿐이다. `lists.json`은 없다(관리자 목록은 색인과 기록으로 만든다).
- `lines/report.json`(C2의 칸 + 더한 칸):
  - `mapVersion`, `listed`(목록의 공고 수), `listComplete`, `postings`(색인 공고 수), `postingsFailed`(이번에 상세를 받지 못한 공고), `postingsPending`(시간 상한·연속 실패·끊김으로 이번에 받지 않은 공고), `lines`(색인의 서로 다른 키 수)
  - `byStatus{mapped, excluded_qsh, excluded_none, undecided, failed}`, `bySource{team, rule, llm}`·`byCategory{L..A}`·`topNames`(mapped 줄만), `byCause{위 8가지}`, `unknownTeamNames`(이번 실행에서 정의에 없던 팀 기술·능력 이름 수, 이름은 남기지 않음)
  - `llm{calls, timeouts, inputTokens, outputTokens, cacheWriteTokens, cacheReadTokens, usd, byModel{<응답 model>: {calls, timeouts, inputTokens, outputTokens, cacheWriteTokens, cacheReadTokens, usd}}, capUsd: 10, capReached, pendingLines, estimateUsd}`
    - `pendingLines`는 다음 실행이 LLM을 쓸 수 있을 때 보낼 줄 수다(cause가 UNAVAILABLE인 줄 + FAILED이고 attempts < 3인 줄). 3번을 다 쓴 failed 줄은 `byStatus.failed`·`byCause`에만 보인다.
    - `estimateUsd`는 그 줄을 지금 누계에서 보낼 때의 「Claude 임시값」 추정이다(Sonnet은 누계 $5까지, 그 뒤 Haiku, $10에서 멈춤. 고정 몫은 묶음마다 캐시 쓰기 값으로 셈). 키 없이 처음 배포한 뒤 사용자에게 알릴 금액이다.
    - `calls`는 답을 받은 호출, `timeouts`는 답이 없는 클라이언트 시간 초과다. 화면 줄 'LLM n번(Sonnet a · Haiku b) · $x / $10'의 n은 `calls`이고, `byModel` 키가 `claude-sonnet`·`claude-haiku`로 시작하는지로 나눈다.
  - `run{startedAt, finishedAt, complete}`: `finishedAt`은 매 실행 끝에 쓴다(끊겨도). `complete`는 목록이 완전하고 남은 공고·실패한 공고가 없고 끊기지 않았을 때만 참이다.
- 비용 기록 `<data-dir>/llm-spend.json`(= `<CAREER_DATA_DIR>/lv-stat/llm-spend.json`, 0600): `{schema: "lv-stat-spend/1", totalUsd, byModel{<model>: {calls, timeouts, inputTokens, outputTokens, cacheWriteTokens, cacheReadTokens, usd}}, days{"YYYY-MM-DD"(UTC): {같은 칸}}}`.
  - 답을 받은 호출은 응답의 `model`(모르는 이름은 Sonnet 값)과 `usage`(`input_tokens`·`output_tokens`·`cache_creation_input_tokens`·`cache_read_input_tokens`)로 값을 매긴다. 캐시 배수는 쓰기 1.25배(5분), 읽기 Sonnet 5.5 0.05배·Haiku 5.5 0.1배이고, Haiku의 100K 판정은 세 입력 토큰의 합으로 한다(claude-api 스킬).
  - 클라이언트 시간 초과는 그 호출의 상한(`call_bound_usd`)을 `usd`에 더하고 `timeouts`만 센다(R31, 보수적).
  - 프롬프트 캐시: 요청의 system은 지시문 블록 하나이고 `cache_control: {type: "ephemeral"}`(5분)다. user 메시지와 요청 맨 위에는 캐시 표시가 없다. beta 머리는 없다.
- 매핑 잠금은 `<data-dir>/.mapping.lock`이다. `.worker.lock`과 다르다(작업자가 도는 동안 그 자식이 매핑을 돌린다).

**C6 더한 것**
- 작업자 인자 `--map-postings [--retry-failed]`. 시작 매핑과 `--map-postings`는 같은 규칙이다: LLM을 쓸 수 있게 된 UNAVAILABLE 줄과 시도가 3번 미만인 failed 줄을 다시 보낸다. `--retry-failed`는 3번을 다 쓴 failed 줄도 보낸다.
- 환경 변수: `LV_LLM_ENABLED`(정확히 `on`일 때만 LLM. 없거나 다른 값이면 규칙만, 원인 `llm_off`), `ANTHROPIC_API_KEY`(없으면 `no_key`), `LV_BACKEND_URL`(기본 `http://127.0.0.1:18081`), `LV_MAP_POSTINGS=off`(시작 때 매핑을 끔).
- 매핑 자식은 작업자와 같은 python3(`sys.executable`, D5의 판 venv)로 돈다. venv가 없는 판이면 `anthropic`을 불러오지 못해 원인 `no_sdk`로 규칙만 쓴다.
- 손 실행(서버에 접속할 수 있는 사람, README): 보통은 작업자를 다시 시작한다. 3번을 다 쓴 failed 줄까지 보내려면 작업자를 멈추고, 작업자 환경 파일을 읽은 채로 `<base>/current/venv/bin/python3 -I -u <base>/current/service/worker.py --data-dir <dir> --map-postings --retry-failed`를 돌리고, 작업자를 켠다. 까닭은 메모리 한도(512MB)다. 다른 매핑이 돌고 있으면 종료 코드 1이다. GitHub 수동 워크플로(`workflow_dispatch`)는 두지 않는다.
- 꾸러미: `lv-stat/service/requirements-llm.in`(`anthropic>=1,<2`)과 `requirements-llm.lock`(anthropic 1.x와 모든 하위 꾸러미, 해시, cp310·cp312 × manylinux x86_64·macOS arm64). 설치는 `--require-hashes --only-binary=:all: --no-deps`.
- SDK 시험은 `lv-stat/service/tests/test_llm_*.py`(지금 `test_llm_sdk.py` 하나)에만 있다. `LV_REQUIRE_LLM=1`이면 SDK가 없을 때 실패하고, 있으면 건너뛰는 시험이 0개다. 다른 시험 파일 이름은 `test_llm`으로 시작하지 않는다. lock 모양 시험 `tests/test_requirements_llm.py`는 표준 라이브러리만 쓴다.
- 작업자 자체 점검이 `defs/techs.json`을 읽어 본다. 잘못된 정의는 배포에서 막힌다.


### B. 작업자 기술별 LV

1. **정의 파일(A1, B가 씀)**
   - `defs.load(path=None) -> Defs`. None은 `defs/techs.json`이고, 13가지 엄격 검사를 한다.
   - B가 쓰는 것은 `.techs`·`.kinds`·`.canonical()`·`.detectable_names()`·`.languages()`·`.dict_version`뿐이다.
   - 작업자 프로세스(analyze·phase2)는 처음 쓸 때 읽는다. techtags는 자기 하위 프로세스에서 서비스 폴더를 `sys.path` 끝에 더해 읽는다.
   - 시험의 합성 정의 `s2fixture.MINI_DEFS`는 A 꼴이고 `defs.validate(MINI_DEFS) == []`다.
2. **`detect` 글을 B가 읽는 법(R3)**
   - 생태계는 글의 접두어로 정한다. deps·imports 어느 칸에 있어도 접두어로 찾는다.

     | 접두어 | 읽는 곳 | 같다고 보는 것 |
     |---|---|---|
     | `npm:` | package.json 의존성 | 같은 이름 |
     | `pypi:` | requirements*.txt·Pipfile·pyproject.toml·setup.py | 같은 PEP 503 이름 |
     | `maven:` | pom.xml·build.gradle(.kts) | 같은 `group:artifact` |
     | `pub:` | pubspec.yaml | 같은 이름 |
     | `go:` | go.mod(`// indirect` 뺌) | 같은 모듈 경로 |
     | `java:` | .java·.kt import | 같거나 `.` 하위 |
     | `py:` | .py·.ipynb import | 같거나 `.` 하위. `from X import a`는 `X.a`도 |
     | `js:` | .js·.jsx·.mjs·.cjs·.ts·.tsx·.vue·.svelte import | 같거나 `/` 하위. 상대 경로는 뺌 |

   - 끝이 `/`·`*`면 접두사다. 비교는 대소문자를 무시한다.
   - `files`는 레포 상대 경로에 `fnmatch.fnmatchcase`로 맞춘다. 그래서 `Dockerfile`은 루트만, `**/Dockerfile`은 하위 폴더만 잡는다.
   - `configs`는 내 줄을 소문자로 바꿔 부분 글로 찾는다. 대상 파일은 의존성 파일·code·config·notebook이다.
   - 모두 내 줄(blame)일 때만 '썼다'다. 색인이 blame하지 않은 파일은 내 커밋이 건드렸으면 다시 blame한다.
   - 모르는 접두어는 ValueError다. 꼬리표가 실패하고 2단계는 skipped다. 진짜 정의 시험이 막는다.
3. **B가 정의에서 찾는 이름**
   - `techtags.REQUIRED_NATIVE`가 모두 풀려야 한다: 배포 대상, 게이트 프레임워크, DB 이름(`SQL Server` → MS-SQL 별칭), 데이터 엔지니어 부가 기술, `Airflow`(→ Apache Airflow), `OpenAI`, `Anthropic`.
   - `O_EVIDENCE_NATIVE`는 categories에 `O`가 있는 기술로 풀려야 한다. B5 배포 근거의 대상 이름 + GitHub Actions·Docker다(R17의 Heroku·Netlify·Render·Railway·Fly.io·DigitalOcean·Elastic Beanstalk·Amplify·App Runner·Helm·Dokku·CapRover·Koyeb, R38의 AWS CDK, R30의 Firebase Hosting 포함).
   - Firebase는 두 이름이다(R30). `Firebase`(F·D: BaaS·Firestore)는 SDK 의존성·import 근거로만 붙고 O 근거가 아니다. `Firebase Hosting`(O)은 B5가 `paas.firebase`(firebase.json의 hosting·functions)와 `firebase deploy` 근거에서만 낸다.
   - 제공자 이름 끝의 `(로컬)`은 떼고 찾는다.
   - 못 풀면 그 꼬리표는 버리고 `tags.json.unmapped`에 남긴다.
4. **갈래**: 작업자는 `techtags.BRANCH_KEYS`의 12쌍 (C, 이름)으로 근거를 찾는다.
   - 12쌍: B async·batch·realtime·external, F external·mobile, E dataplatform, A llm·ml·finetune_serving·mlops·vision
   - `branches[].evidence`는 사람이 읽는 글로만 본다. 이름·카테고리는 C1 그대로여야 한다.
5. **C4 풀이(웹이 따라야 함)**
   - 항목이 있고 `lv: null`이면 그 후보는 '모름'이다(W6, R36). 규칙 2~5 어디서도 0이 아니다.
   - 항목이 없을 때만 detectable 판정과 '없으면 0'을 쓴다.
   - 예외(W4, R34): 규칙 2에서 relation `example`인 이름이 더하는 종류 후보 `byKind[n.kind]`는 칸이 있고 lv가 숫자일 때만 후보다. 칸이 없거나 `lv: null`이면 후보가 아니다. 0도 '모름'도 더하지 않고, 그 이름의 값은 byTech·byLanguage 후보와 detectable 판정으로 정한다.
   - 작업자 보증: `detectable[C]`에는 그 C의 byTech·byLanguage 항목이 `lv: null`인 이름이 없다.
   - 1단계와 `skipped`
     - `detectable = {}`, `usedTechs = []`이고 byTech·byLanguage는 빈다.
     - byKind(정의 종류)·byBranch(12쌍)는 `lv: null` 항목으로 있다.
   - `done`·`cut`
     - byKind·byBranch는 모두 있다. 웹 W2의 '없는 칸'은 정의 판이 다를 때뿐이다.
     - O에서 잴 수 있고 usedTechs에 있지만 O 배포 근거가 없는 이름은 `byTech.O`에 `{lv: 0.0, unknown: 0, repos: 0}`가 있다.
6. **프로필 2판 세부(C3 보충)**
   - 항목 모양은 정확히 `{lv, unknown, repos}`다.
     - repos: B는 부분집합의 단위 수, 그 밖은 레포 수다.
     - 안 잰 항목은 `{lv: null, unknown: 0, repos: n}`이다.
   - `method = "lv-stat-s2-20261128"`이다(고침 5로 F 값이 바뀜).
   - `dictVersion`은 정의의 `dict_version`이다.
   - `variables` 키는 추출기 변수 id다.
   - byTech에는 kind `ai_tool`·`language` 이름이 없다.
   - byKind는 정의 종류 중 categories에 그 C가 있고 `ai_tool`이 아닌 것이다.
   - L은 `byTech: {}`, `byBranch: {}`이고, `byKind.language`는 구성 언어의 L LV 중 최고다.
   - `phase2`
     - running: 1단계만 있음. 2단계가 기다리거나 도는 중이다.
     - done: 끝.
     - cut: 10분 상한이나 묶음 수 상한. 남은 항목은 null이다.
     - skipped: 2단계를 안 함(작업자 다시 시작·꼬리표·계산 실패). 1단계 그대로다.
     - 작업자가 시작할 때 running은 skipped가 된다.
7. **모노레포 단위(R20, 읽는 법은 R35)**
   - 빌드 파일(backend_gate와 같은 이름, `*.csproj` 포함)이 있는 폴더가 2개 이상인 레포만 폴더마다 단위다.
     - 키는 `<레포>/<폴더>`이고, 루트 폴더는 `<레포>`다. 레포 키에는 `/`가 없다.
     - 어느 폴더에도 없는 파일은 그 레포의 모든 단위에 든다.
   - 꼬리표는 단위마다 붙는다.
   - B는 단위마다 잰다. 가상 사람의 색인을 그 폴더(+공유 파일)로 거른다.
   - L·O·E·D·F·A는 단위를 그 레포로 바꿔 레포별 s2 재료로 센다. 폴더별 재료가 없고, 만들면 설계 3장의 5가지 고침을 넘는다.
   - 알려진 섞임: 같은 레포 안 두 백엔드 단위는 B 값에 들어가는 D 깊이·O LV를 그 레포 것으로 같이 쓴다. 게이트·로그인·WAS·API·로그 변수는 폴더로 거른 값이다.
8. **작업자 안 파일(웹은 읽지 않음)**
   - `<work>/<jobId>/phase2.json`: `lv-stat-phase2/1`. 칸은 jobId·namespace·subjectId·queuedAt·usedS·step start|cheap|backend·queue·next·truncated.
   - `<work>/<jobId>/out/P01/tags.json`: `lv-stat-tags/1`, units·folders 포함.
   - subset 요청·결과 파일(`units` 칸)
   - 가상 사람 `P02`~`P99`: 색인 hard link 또는 폴더로 거른 사본
9. **작업자 차례(C6 보충)**
   - 시작: recover(running 2단계 → skipped) → 줄 매핑 자식(A10). 자식은 고리마다 거두고, 끝날 때 끝낸다.
   - 고리: 대기 요청의 1단계 → 기다리는 2단계 조각(대기 요청이 생기면 묶음 사이에서 돌려줌) → 쉼.
   - 「Claude 임시값」: `PENDING_MAX = 2`, `BUDGET_S = 600`.
   - `--once`는 그 요청의 2단계까지 돈다.
   - 2단계는 `<data>/lines/<64 hex>.json` 중 `schema "lv-stat-line/1"`·`status "mapped"`(cause와 관계없이)만 읽기만 한다.
10. **s2 레포별 칸 이름(참고)**
    - B1: `dates_by_repo`
    - B2: `pairs_by_repo`, `parts.local_pairs`, `techs_by_repo`, `features_by_repo`
    - B3·B4: `api_calls.keys_by_repo`·`external_keys_by_repo`·`mobile_keys_by_repo`, `data_io.keys_by_repo`, `data_io.state 'unknown_mobile'`, `stats.mobile.repos`
    - B5: 배포 항목 `providers`
    - B6: `backend.was.WAS4.detail_by_repo[r].branches`


### C. 웹

## CONTRACT ADDITIONS

약속 C1~C6의 이름은 바꾸지 않고, 정해지지 않은 뜻만 더한다.

1. **lineKey(약속 C2를 좁힘, Task A2와 같음)**
   - 차례: NFC → Unicode White_Space 25자(U+0009–000D, 0020, 0085, 00A0, 1680, 2000–200A, 2028, 2029, 202F, 205F, 3000)의 묶음을 한 칸으로 → 앞뒤 U+0000–U+0020을 지움 → UTF-8 sha256 16진수. 정리한 글이 비면 키가 없다(작업자 None, 웹 null). 백엔드 `SkillCategoryService.fingerprint`와 같다.
   - 웹은 `frontend/lib/server/lv-mapping.ts` `lineKey`에 이 25자를 이스케이프 정규식 `/[\t\n\v\f\r \x85\xa0\u{1680}\u{2000}-\u{200a}\u{2028}\u{2029}\u{202f}\u{205f}\u{3000}]+/gu`로 쓰고, 앞뒤는 `/^[\x00-\x20]+|[\x00-\x20]+$/gu`로 지운다. JS `\s`·`trim()`은 쓰지 않는다.
   - 이스케이프는 `\u{…}`(정규식은 `u` 깃발)·`\xHH`만 쓴다. 제어 글자도 `\x85`·`\x1f`처럼 쓰고, `\u` 뒤에 16진수 네 자리를 붙인 꼴은 쓰지 않는다(도구 호출 글에서 날 글자로 풀린다). Task C9 Step 4가 소스에 날 특수 글자와 그 꼴이 없는지 본다.
   - 시험 값은 A2/A9 표를 따른다(Task A2 `VECTORS` = Task A9가 CONTRACT.md `## 공고 줄 기록 (lines/)`에 적는 표. Task C9 `line key`는 그 19행을 같은 차례로, 이스케이프로 적어 시험한다. 앞뒤 특수 공백 Java 행은 `["\xa0Java\u{2028}", KJ]`이고 `["Java", KJ]` 바로 다음이다).
   - Python 3.10(Unicode 13)과 Node ICU는 13.0 뒤에 생긴 글자의 NFC에서만 다를 수 있다.
2. **언어 이름의 종류**: 줄 기록 `names[].kind`가 프로그래밍 언어면 `"language"`다. 정규 이름은 Linguist 이름이고 `categories.L.languages`·`byLanguage`의 키와 같다. 웹 줄 점수 2번이 이 값으로 L(`languages`)과 L 밖(`byLanguage`)을 가른다. 다른 종류 이름은 정의 파일 그대로다(`backend_framework`·`frontend_framework`·`rdbms` 등, `framework`는 없다).
3. **줄 점수 웹 보충(약속 C4의 '없음'의 뜻)**
   - W1: 이름 칸이 없는데 그 이름이 `usedTechs`에 있으면 '모름'이다. L의 언어는 C4대로 0.
   - W2: `phase2 !== "done"`이면 없는 `byKind`·`byBranch` 칸은 '모름'이다.
   - W3: 5번에서 `categories[c].lv === null`이면 그 줄의 c는 '모름'이다.
   - W4: '예시' 이름의 종류 `byKind[n.kind]`는 `lv`가 숫자일 때만 후보다. 칸이 없거나 `lv: null`이면 후보가 아니다(0이 되지 않는다). 그래서 잴 수 없는 이름의 '예시' 줄은 그 종류 값이 있을 때만 값이 나고, 아니면 모름이다.
   - W5: 계산은 0.1 단위 정수로 한다. `categoryValues[c] = round(v×10)×2`, 점수는 `round(Σ×2/n)`, 정확한 .5는 올림. 같은 lineKey는 한 번 센다. Q·S·H 등 모르는 코드는 무시한다.
   - W6: `byKind`·`byBranch` 칸이 있는데 `lv: null`이면(1단계가 null로 씀, 2단계 cut·실패 묶음) 그 후보는 '모름'이다. `phase2`와 관계없다. 0은 칸이 없을 때만, W2대로 `phase2 === "done"`일 때만 나온다(3·4번). 후보가 여럿이면 2번처럼 모름이 아닌 후보의 최댓값이고, 모두 모름이면 모름이다.
4. **줄 기록의 `cause`·`source`(Task A2)**
   - 웹은 `cause`를 null이거나 글로 읽는다. 칸이 없거나 다른 형이면 그 기록을 버린다(`LV line records ignored`).
   - 점수에는 쓰지 않는다. `mapped` 줄은 `cause`가 있어도(규칙 대체 답) 다른 `mapped` 줄과 같이 점수를 낸다.
   - `source`는 `team`·`rule`·`llm`만 받는다.
   - `attempts`(약속 C2)는 웹이 읽지 않는다. 있어도 그 칸 때문에 기록을 버리지 않는다.
5. **my-levels LV_STAT 답**
   - `version`은 이 길에서 쓰지 않는다. RDS 길에서만 필수이고, 없으면 400이다. `taxonomyVersion`은 물은 값, 없으면 `""`.
   - 행: `keywordId` = lineKey, `text: ""`. 값이 하나도 없는 줄은 행이 없다.
   - `axes[c]`는 아는 줄이 있는 카테고리만 둔다. `lines` = 아는 줄 수, `unknownLines` = 모름 줄 수.
   - 새 칸:
     - `unknownAxes: {c: 모름 줄 수}`: 그 공고 줄의 c가 내게 모두 모름.
     - `profileVersion: 1 | 2`.
     - `phase2: LvPhase2 | null`.
   - 그 공고의 축 = `axes`와 `unknownAxes`의 키를 합친 것.
   - `mapping`: 색인에 있으면 `mapped`이고 `lines` = 그 공고 `lineKeys` 수(뺀 줄 포함). 없으면 `not_mapped_yet`, 0.
   - 백엔드를 부르지 않는다.
6. **경쟁자 세부**
   - 저장 회원은 `saved_jobs.job_id = jobId`다. 게스트는 `guests` 표, 데모는 SQLite `users.email = demo@career.dev`로 가린다.
   - 계정 비교는 대소문자를 무시한다. 경쟁자 축 값은 그 사람 프로필로 같은 줄 점수를 낸 값이다. 평균은 `round(합/인원)`.
   - 그 공고에 축이 없으면(매핑 전, 뺀 줄뿐) 저장 회원을 읽지 않고 null이다.
   - 캐시 키 `lvDataDir()\nprofileNamespace()\njobId`, 60 000ms.
   - 서버 기록 이름은 10번에 있다.
7. **분석 칸·공고 화면 표시**
   - `phase2 === "running"`이면 '기술별 계산 중'을 보이고, 요청이 끝났어도 30초마다 다시 읽는다(최대 24번, 「Claude 임시값」).
   - 그 기다림 동안 401·404만 기다림을 끝낸다. 그 밖의 실패·모양이 다른 200·끊김은 24번 중 한 번으로 센다(Task D1의 더 읽는 3번과 같은 규칙).
   - 분석 칸의 `isReading`은 `lv-stat-profile/1`·`/2`를 모두 받는다.
   - 1판은 '다시 분석하면 기술별 역량이 나옵니다'를 보인다.
   - 매핑 전 공고는 '이 공고의 요건 줄은 아직 매핑 전이에요.'를 보인다.
   - 경쟁자가 없으면 '경쟁자가 3명 이상이면 비교선이 보입니다'를 보인다.
8. **매핑 점검 API**
   - `GET /api/lv-stat/mapping` → `{report: LvMappingReport | null}`. 로그인한 회원과 데모 계정이 읽는다.
     - 옮기는 칸: `schema`, `updatedAt`, `postings`, `lines`, `listed`, `listComplete`, `postingsFailed`, `postingsPending`, `byStatus`, `bySource{team, rule, llm}`, `byCategory`, `byCause`, `topNames`, `llm{calls, timeouts, inputTokens, outputTokens, cacheWriteTokens, cacheReadTokens, usd, capUsd, capReached, byModel, pendingLines, estimateUsd}`, `run{startedAt, finishedAt, complete}`.
     - `byModel`의 칸마다 `{calls, timeouts, inputTokens, outputTokens, cacheWriteTokens, cacheReadTokens, usd}`(`LvSpend`)를 옮긴다. 수는 0 이상 정수이고 `usd`는 0 이상 유한수다. `llm`이나 `byModel` 칸에 이 칸이 없거나 틀리면 보고서를 버린다(`LV mapping report ignored`).
     - Task D8은 이 API로 `llm.cacheReadTokens > 0`인지(프롬프트 캐시가 듣는지)와 `llm.timeouts`를 적는다.
     - 그 밖의 칸(`mapVersion`·`unknownTeamNames` 등)은 옮기지 않는다.
   - `GET /api/lv-stat/mapping/lines?status=excluded_none|undecided|failed&offset=` → `LvMappingLines`(Task C9).
     - 쪽마다 20줄, 링크 3개까지. `href = /jobs?job=<be:id 인코딩>&view=posting`. 항목 `source`는 `team`·`rule`·`llm`.
     - 글은 첫 공고 상세의 필수·우대 항목에서 그때 찾는다.
   - 관리자 화면은 `/admin?tab=lv-mapping`이고 탭 목록에는 넣지 않는다.
9. **관리자 숫자 줄(Task C10)**
   - Sonnet a·Haiku b = `llm.byModel` 중 이름이 `claude-sonnet-`·`claude-haiku-`로 시작하는 것의 `calls` 합이다. n은 `llm.calls`다.
   - 이유 이름: `llm_off` LLM 꺼짐 · `no_key` 키 없음 · `no_sdk` SDK 없음 · `cap_reached` $10 상한 · `key_rejected` 키 거절 · `api_error` 호출 실패 · `bad_output` 답 모양이 틀림 · `refusal` LLM 거절. 모르는 이유는 키 그대로다. 0인 이유는 빼고, 모두 0이면 '없음'이다.
   - '마지막 실행' 줄: `listComplete`면 '다 받음', 아니면 '일부만 받음'. 끝 글은 `run.complete`만 본다(참이면 '다 끝남', 거짓이면 '다 끝나지 않음'). 끝까지 돌았어도 상세 실패가 있으면 거짓이다(Task A9).
10. **서버 기록 이름**(경로·글·id 없음): `LV line records ignored {count}`, `LV posting index ignored`·`LV mapping report ignored {error:"ShapeMismatch"}`, `LV mapping report failed {error}`, `LV mapping lines failed {error}`, `LV posting detail failed {postingId, error}`, `LV competitor profiles skipped {count}`.


### D. 배포·확인

## CONTRACT ADDITIONS

1. **venv(C6를 자세히):** 위치 `<판>/venv/`(= `~/lv-stat/staging/releases/<커밋>/venv`), 다 만든 표시 `<판>/venv/.lv-ready`. 만드는 법: `python3 -m venv` → `venv/bin/python3 -I -m pip --isolated install --no-input --disable-pip-version-check --require-hashes --only-binary=:all: --no-deps -r <판>/service/requirements-llm.lock`(A11) → `import anthropic` 확인. 기록 `~/lv-stat/staging/venv-build.log`(0600).
2. **작업자 인터프리터:** venv가 있으면 `ExecStart=<base>/current/venv/bin/python3 -I -u <base>/current/service/worker.py --data-dir <lvdata>`. 작업자의 `sys.executable`이 venv python3이고, A10 `start_mapping`이 `sys.executable`로 띄우는 매핑 자식도 venv다(R8). venv가 없으면 시스템 python3(`anthropic` 없음 → 원인 `no_sdk`, 규칙만). 자체 점검은 새 판의 venv python3로 돈다.
3. **CI 로그의 LLM venv 줄은 정확히 하나:** `LLM venv: anthropic <판>` / `::warning::LLM venv 를 만들지 못해 LLM 없이 돕니다(규칙만)…` / `::warning::requirements-llm.lock 이 없어 LLM venv 없이 돕니다(규칙만)`.
4. **배포 입력과 작업자 환경 파일(R2):**
   - 입력 env(`staging-lv-worker` 잡에만): `LV_GITHUB_TOKEN`(Secret `STAGING_LV_GITHUB_TOKEN`), `LV_ANTHROPIC_API_KEY`(Secret `STAGING_LV_ANTHROPIC_API_KEY`), `LV_LLM_ENABLED`(변수 `STAGING_LV_LLM`).
   - 키 형식 `^sk-ant-[A-Za-z0-9_-]+$`. 스위치 값 `on`·`off`·빈 값(= off)만, 그 밖이면 2로 끝나고 아무것도 바꾸지 않음.
   - `~/career-data-staging/lv-worker.env`(0600) 줄 차례: `LV_GITHUB_TOKEN=`(있을 때), `ANTHROPIC_API_KEY=`(있을 때), `LV_LLM_ENABLED=on|off`(늘), 그 밖의 줄. 빈 Secret은 그 줄의 서버 값을 둔다. 스위치는 늘 변수 값.
   - 출력: `작업자 환경 파일을 썼습니다(…; GitHub 토큰 있음|없음, Anthropic 키 있음|없음): <path>` 또는 `작업자 환경 파일 그대로(같은 내용; …): <path>`. 스위치 on·키 없음이면 `::warning::LLM 스위치가 on 인데 Anthropic 키가 없습니다 — 줄 분류는 규칙만(no_key)`. 배포가 성공하면 맨 끝 결과 줄 앞에 `LLM 스위치: on|off` 한 줄(R29, 키는 찍지 않음, 실패한 배포는 찍지 않음).
   - 비밀을 담는 셸 이름 `token key t k old_t old_k rest line`은 첫머리에서 `unset`.
5. **유닛 환경:** `Environment=LV_BACKEND_URL=http://127.0.0.1:18081`(셸 변수 `backend_url`). 스위치는 유닛에 없다.
6. **시험 전용 배포 env:** `LV_PIP_FIND_LINKS=<폴더>`이면 pip이 `--no-index --find-links <폴더>`.
7. **LLM 시험(A11이 만든다, R6):** `anthropic`이 있어야 하는 시험은 `lv-stat/service/tests/test_llm_*.py`에만. SDK가 없으면 skip, `LV_REQUIRE_LLM=1`이면 skip 대신 실패. 그 밖의 시험·모듈은 `anthropic`을 맨 위에서 import하지 않는다(plain 3.10 실행이 통과하게). D7은 하나도 안 돌았거나 건너뜀이 있으면 실패로 본다.
8. **CD:** 작업자 경로 필터 `^(lv-stat/service/|deploy/lv-stat/|\.github/workflows/cd\.yml)`. 모두 배포 목록(비교할 커밋이 없을 때의 1판 갈래) `job-skill/ backend/ frontend/ lv-stat/service/`. 손 실행 입력은 더하지 않는다(R28). `staging-lv-worker`: `timeout-minutes: 15`, 잡에 `name:`이 없어 잡 이름은 `staging-lv-worker`(17의 다시 돌리기가 이 이름으로 찾음, D6 시험).
9. **CI:** `lv_stat` 경로에 `cd.yml`. lv-stat 잡: plain 3.10 suite → `$RUNNER_TEMP/lv-llm` venv(1과 같은 pip 플래그) → `LV_REQUIRE_LLM=1 … -p 'test_llm_*.py'`(0개·건너뜀이면 실패) → 내 줄 뽑기 자체 시험 → `bash -n deploy/lv-stat/deploy_worker.sh` + deploy 시험. `timeout-minutes: 15`.
10. **데이터 폴더:** `<CAREER_DATA_DIR>/lv-stat/`는 0700(배포마다 맞춤).
11. **판 표시:** `.ready`는 실패하지 않은 판. 자체 점검 실패·되돌린 판(지금 도는 판이 아니면)은 `.ready`를 지우고, 다음 성공한 배포가 지운다.
12. **웹 분석 칸(CONTRACT '읽는 차례', R16):** 결과를 기다리는 동안 401·404만 기다림을 끝내고, 그 밖의 실패·모양이 다른 200·끊김은 그 기다림의 한 번으로 센다(D1의 3번 더 읽기, C7의 2단계 기다림 모두). POST 409면 GET을 곧바로 한 번. `isReading(body)`는 모양만(`job`·`profile`이 null 또는 객체) 보고 schema는 보지 않는다. C7이 타입만 `LvAnyProfile`로 넓힌다.
13. **작업자:** `analyze.CloneTimedOut`. 받기 몫에서 끊긴 레포는 '시간 상한' 메모. 디스크 경고 줄 `…레포 %d개 중 %d개 받음, %d개는 받기 실패, %d개는 받지 않음(…)`. 「제안」 본인 소유 레포의 내 커밋 확인이 `GitHubError`면 넣는다.
14. **CONTRACT `## 사용자에게 보이는 글`(R19):** 화면·요청 `error`·`repos.notes`의 단일 목록. 하위 절 `### 분석 칸`·`### 웹 API 오류(error)`·`### 요청 실패 글(jobs의 error)`·`### 레포 메모(repos.notes)`, 줄 꼴 `` - `글` — 이름(파일) · 언제 ``. D2·C6~C10이 자기 글을 더한다(다른 화면은 하위 절을 더함). 경쟁자 안내 문장은 C7만 쓴다.
15. **LLM을 부르는 조건(R2 + A):** `LV_LLM_ENABLED == "on"`이고 `ANTHROPIC_API_KEY`가 있고 `anthropic`을 불러올 수 있고(venv) 누계 상한에 닿지 않았을 때만. 아니면 규칙만 쓰고 줄에 원인(A의 이름: `llm_off`·`no_key`·`no_sdk`·`cap_reached`·`key_rejected` 등)을 남긴다. 모델·값은 R1(A7). D는 report 칸만 읽는다.
16. **다시 보내기(R28):** 매핑은 작업자가 시작할 때만 돈다(A10 `start_mapping`: 작업자와 같은 python3로 `worker.py --data-dir <dir> --map-postings` 자식 하나). 시작마다 새 공고, LLM을 쓸 수 있게 되면 `cause`가 LLM을 쓸 수 없던 원인 중 하나인 줄(A9의 UNAVAILABLE 묶음: `llm_off`·`no_key`·`no_sdk`·`cap_reached`·`key_rejected`), 시도가 3번 안 된 `failed` 줄(줄 기록 `attempts`, 줄마다 모두 3번까지)을 다시 한다. 손 GitHub 워크플로는 없다. 서버에 들어갈 수 있는 사람은 CLI `--map-postings [--retry-failed]`(A10)를 쓸 수 있다(D6 README, 작업자를 먼저 멈춤). 실행의 끝 판단은 `run.finishedAt`이 그 시작(작업자를 다시 켠 배포 잡의 시작)보다 늦고 `run.complete`가 참인 것이다.
17. **작업자 다시 켜기(R29):** 변수·Secret을 바꾼 뒤나 매핑을 이어 돌릴 때: develop의 최신 CD 실행(끝남, `headSha` = develop 끝, `staging-lv-worker`가 건너뜀이 아님)의 그 잡만 `gh run rerun <run-id> --job <job-id>`로 다시 돌린다(같은 커밋, 배포 스크립트는 늘 서비스를 다시 켠다). 배포 로그의 `LLM 스위치: on|off`로 변수 값을 받았는지 본다. 옛 값이거나 고를 실행이 없으면 `lv-stat/service/` 아래 문서만 바꾼 커밋을 develop에 병합해 새 작업자 배포를 부른다. `workflow_dispatch`는 쓰지 않는다(R28).
18. **D8이 읽는 report 칸(A9가 쓰고, 웹은 C2 `readMappingReport`로 읽어 C8 `GET /api/lv-stat/mapping`으로 준다):** `run{startedAt, finishedAt, complete}`, `listed`, `listComplete`, `postings`, `postingsFailed`, `postingsPending`, `lines`, `byStatus`, `bySource{team, rule, llm}`, `byCategory`, `topNames`, `byCause`, `llm{calls, timeouts, cacheWriteTokens, cacheReadTokens, usd, capUsd, capReached, byModel{<모델>: {calls, timeouts, inputTokens, outputTokens, cacheWriteTokens, cacheReadTokens, usd}}, pendingLines, estimateUsd}`. 세 칸 `timeouts`·`cacheWriteTokens`·`cacheReadTokens`는 `llm`과 `byModel`의 모든 항목에 있다(0 이상 정수, R44). `bySource`·`byCategory`·`topNames`는 D8-C3·D8-E1이 적고, `llm.cacheReadTokens > 0`인지와 `llm.timeouts`는 D8-D2가 적는다.

## 진행 기록

### 2026-11-29 스테이징 2판 검증

PR #32의 제품 코드 `8f05368`을 develop `f0ebe86`에 병합해 스테이징에 배포했다.

| 확인 항목 | 결과 |
| --- | --- |
| 서비스 시험 | Python 3.12(294.593초)와 CI 3.10(257.374초)에서 각각 635개 중 627개 통과. 건너뛴 SDK 시험은 두 판의 별도 환경에서 각각 8/8 통과 |
| 나머지 시험 | CI 7/7개 잡 성공. 파이프라인 97/97, 배포 시험 57/57, 웹 API 163/163(DB 시험 2개 포함), 브라우저 E2E 73/73 통과 |
| 배포·운영 | 스테이징 작업자 SDK 1.17.0. 운영 분석·매핑 API는 모두 HTTP 404. 운영 응답 중앙값은 배포 전 0.149449초, 배포 뒤 0.161524초(각 5회, 1.08배). 작업자 CPUQuota 변경 0건 |
| 호환성·대기 | 기존 1판 프로필은 매핑된 공고에서 수치 축 2개와 모름 11줄, 재분석 안내를 표시했다. 첫 매핑 중 보낸 분석 요청의 대기는 약 1.5초였다. |
| 실제 공고 레이더 | 같은 사람의 5개 공고에서 점수가 있는 축은 각각 6·4·5·4·7개, 모름 줄 합계는 0·2·3·1·6줄이었다. 공고마다 축 구성과 점수가 달랐고, 줄로 재계산한 점수가 5/5개 공고의 모든 축과 일치했다. Q·S·H 축 0개, 화면 오류 0건. |
| 기술 이름별 점수 | 단일 언어 줄의 SQL 0점, Python 74점, PHP 0점이 각 언어의 분석값과 일치했다(100점 척도). |

분류 대상은 전체 줄에서 Q·S·H 및 그 밖의 제외 줄을 뺀 수다. LLM을 끈 재시도에서 최초 상세 조회 실패 4건을 모두 복구했다.

| 매핑 집계 | LLM 끔(재시도 후) | LLM 켬(승인 후) |
| --- | ---: | ---: |
| 대상 공고 중 처리한 공고 | 681/681 | 681/681 |
| 전체 줄 | 6,908 | 6,908 |
| 제외 줄(Q·S·H / 그 밖) | 190 / 1,860 | 183 / 2,862 |
| 분류 대상 중 매핑한 줄 | 3,839/4,858 (79.02%) | 3,863/3,863 (100%) |
| 매핑 출처(팀 / 규칙 / LLM) | 3,796 / 43 / 0 | 3,649 / 30 / 184 |
| 미결정 줄 / 실패 줄 | 1,019 / 0 | 0 / 0 |
| LLM 재분류 대기 줄 / 예상 잔여 비용 | 1,397 / 3.371415달러 | 0 / 0달러 |

최종 카테고리별 매핑 수는 L 951, O 531, B 1,729, E 319, D 788, F 391, A 502줄이다. 한 줄이 여러 카테고리에 들어갈 수 있다. 사람 판정과 비교한 분류 정확도는 N/A다.

승인 후 작업자가 기록한 비용은 Sonnet 70회 0.8775526달러, Haiku 0회 0달러다. 캐시 쓰기 6,629토큰, 읽기 457,401토큰, 시간초과 0회였다. 일반 회원의 관리자 줄 목록 요청은 HTTP 403이었다. 관리자 화면의 비용 표시와 Console 청구액 대조는 남아 있다.

2판 프로필 4개 모두 기술별 계산을 마쳤다(`phase2=done`). 백엔드(B) LV는 4명 모두 0, 모름 항목 0개였고 판정 불가인 사람은 0명이었다. 운영 배포(O)는 M0가 LV 1.5·모름 0개, 나머지 3명은 각각 LV 0·모름 1개였다. 이 세 프로필은 각자 발견한 레포 40개 중 각각 4·40·4개를 분석했고 분석 실패는 0건이었다.

같은 공고를 다른 회원 2명이 저장했을 때는 경쟁자 수와 비교선이 숨겨졌다. 3명이 저장하자 M0에게 보인 3인 평균은 프로그래밍 33점·데이터베이스 0점·AI 0점이었다. M0도 저장한 뒤 M1에게 보인 본인 제외 3인 평균은 각각 58·2·8점이었다. 두 경우 모두 직접 계산한 정수 평균과 화면의 비교선 좌표가 일치했다. 응답에 노출된 다른 회원의 식별자와 개별 점수는 0건이었다. 시험용 별 4개를 모두 해제하고 네 회원의 저장 목록을 확인했다. 캐시 만료 뒤 비교선이 사라졌고 브라우저 오류는 0건이었다.

사용자 결정에 따라 줄 분류 LLM을 끄고 작업자를 재시작했다. 19:13:34~19:13:35 KST에 실행한 매핑은 공고 681/681개, 전체 6,908줄 중 매핑 3,863줄, 미결정·실패·대기 0줄로 끝났다. 추가 호출 0회, 추가 비용 0달러였고 작업자 누계는 70회·0.8775526달러였다.

# 물리 설계 (PostgreSQL 17 로컬 · 18 AWS RDS)

논리 설계([ERD](erd.png))를 실제 DB에 만들 수 있게 옮겼다.

![물리 설계 ERD](erd-physical.png)

- DDL: [`db/schema.sql`](../db/schema.sql)
- 시험: 2026-10-27, 시험용 PostgreSQL 17에서 표 12개가 오류 없이 만들어지고 제약이 동작하는 것을 확인했다.
- 2026-10-28 버린 공고 표(`listing_seen`)를 더했다가 2026-10-29 뺐다(사용자 결정 — '연속 5개 멈춤'을 없애 쓸 곳이 없음). 지금 표는 12개. 2026-10-29 AWS RDS(PostgreSQL 18)에도 같은 DDL로 만들었다.
- 2026-10-29 바꿈(사용자 결정): 웹 상세 화면에 원문을 보여 주려고 **본문 HTML(`body_html`)**을 담고, 노트북에서만 열 수 있는 경로 칸(`raw_path`, `file_path`, `ocr_path`)은 뺐다(팀원·웹은 못 쓰는 값). 이미 만든 DB는 `py -3.12 db_load.py migrate-body-html` 로 바꾼다(원본 파일로 본문을 채운 뒤 경로 칸을 뺌).
- 2026-10-31 바꿈(사용자 결정): 표를 `job` 스키마에서 기본 스키마 **`public`**으로 옮겼다. BE가 이 표들과 바로 조인하므로 폴더를 나눌 까닭이 없다. 이미 만든 DB는 `db/migrations/003_public_schema.sql`로 옮긴다.
- 2026-10-31 바꿈(사용자 결정): **사전의 원본을 DB로** 옮겼다(`capabilities.json` 삭제). 팀원이 RDS에서 SQL로 사전을 고치면 다음 추출부터 쓰이고, 바뀐 줄은 **사전 변경 기록(`dictionary_change`)**에 트리거가 남긴다. 파일에만 있던 스킬이 아닌 낱말은 `exclude_word` 표로, 기술의 대표 능력(파일의 첫 번째 능력)은 `tech_capability.is_primary`로 옮겼다. 빈 DB는 `db/seed_dictionary.sql`(DB에서 내려받은 사전)로 채운다. 이미 만든 DB는 `db/migrations/004_dictionary_in_db.sql`로 바꾼다. 지금 표는 14개.
- 2026-12-01 더함(사용자 결정): **⑤ 회사에 맞춘 평가** — 회사 정보(`company_profile`)와 더 볼 쪽(`posting_focus`) 표 2개. 이미 만든 DB는 `db/migrations/012_company_focus.sql`로 바꾼다. 지금 표는 16개.

표와 칸의 한글 이름은 DDL의 `COMMENT`로 DB 안에도 남겨 두었다.
모든 표는 기본 스키마 `public`(DB 안의 폴더)에 있다. BE 표도 같은 곳에 두고, 표 이름만 써서 바로 조인한다(예: `posting`).

## 정한 규칙

| 항목 | 규칙 | 예 |
|---|---|---|
| 스키마 | 모든 표를 기본 **`public`** 스키마에 둔다. BE 표도 같은 곳이라 BE 표 이름은 이 표들과 겹치지 않게 정한다 | `posting` |
| 이름 | 영어 소문자 + 밑줄(snake_case), 표 이름은 단수 | `posting`, `site_posting_no` |
| 기본 키 | 표마다 `id` (`bigint`, 자동 증가) | `posting.id` |
| 외래 키 | `<가리키는 표>_id` | `posting.company_id` |
| 정해진 값 | 한글 값 그대로 + `CHECK` (LLM 답과 같은 글자라 바꿀 필요 없음) | `career IN ('신입','경력','신입·경력','언급없음')` |
| 시각 | `timestamptz` (시간대 포함) | `collected_at` |
| 해시 | `char(64)` (SHA-256 16진수) | `raw_hash` |
| 비용 | `numeric(10,6)` (달러, 소수 6자리) | `0.003540` |
| JSON | `jsonb` (안쪽 검색 가능) | `llm_output_raw` |
| 별칭 | `text[]` (글자 목록) + GIN 색인 | `{RDBMS,RDB}` |

정해진 값을 영어 코드(`new`, `experienced`)로 바꾸려면 BE 팀과 맞춘 뒤 `CHECK`만 고치면 된다.

## 표와 칸

### ① 수집

**회사 `company`**
| 한글 | 영어 | 자료형 | 제약 |
|---|---|---|---|
| 회사ID | `id` | bigint | PK |
| 회사 이름 | `name` | text | NOT NULL, UNIQUE |

**공고 `posting`**
| 한글 | 영어 | 자료형 | 제약 |
|---|---|---|---|
| 공고ID | `id` | bigint | PK |
| 회사ID | `company_id` | bigint | NOT NULL, FK → company |
| 사이트 | `site` | text | NOT NULL, 기본값 '사람인' |
| 사이트 공고번호 | `site_posting_no` | text | NOT NULL, **UNIQUE(site, site_posting_no)** |
| 제목 | `title` | text | NOT NULL |
| 사람인 직무 분류 | `site_job_category` | text | |
| 경력 조건 | `career_condition` | text | |
| 최소 요구 연수 | `min_years` | smallint | 0~50 |
| 고용 형태 | `employment_type` | text | |
| 공고 형태 | `kind` | text | NOT NULL, 글/이미지/섞임 |
| 상태 | `status` | text | NOT NULL, 진행/마감, 기본값 '진행' |
| 마감일 | `deadline` | date | 상시채용이면 비움 |
| 본문 HTML | `body_html` | text | 사람인 본문 칸(스크립트 등은 뺌, 이미지 주소는 전체 주소). 웹 상세 화면용, 본문이 없으면 비움 |
| 원본 해시 | `raw_hash` | char(64) | NOT NULL |
| 수집 시각 | `collected_at` | timestamptz | NOT NULL, 기본값 지금 |
| 마지막 확인 시각 | `last_checked_at` | timestamptz | NOT NULL, 본문을 받은 시각(저장 시각이 아님) |
| 기술 카테고리 | `skill_categories` | text[] | 팀원 7개판 코드 목록(L B D E O F A 안에서), 현재 추출 결과의 필수·우대 줄에서 모음. 비면(NULL) 안 붙임(그 외 자리만 있는 공고·아직 처리 전), `{}`면 백엔드·데이터 공고인데 붙일 기술 없음 |

- 2026-11-27 더함(사용자 결정): 공고마다 기술 카테고리를 적는다. 카테고리는 회의에서 정한 팀원 7개판(L 프로그래밍·CS 기초, B 백엔드 개발, D 데이터베이스, E 데이터 엔지니어링·분석, O 인프라·배포·운영, F 프론트엔드·앱 개발, A AI 기술)이다. 줄마다 팀원 결과(글이 같으면)를 쓰고, 없는 줄은 LLM 이 팀원 예시를 보고 붙인 뒤 공고 단위로 모은다(`team_categories.py`). 기타·도구·업종·지원 조건·제외는 공고에 붙이지 않는다. 직무 거르기에서 그 외 자리만 남은 공고는 대상이 아니라 NULL 로 둔다. `db/migrations/011_posting_skill_categories.sql`.

**공고 이미지 `posting_image`**
| 한글 | 영어 | 자료형 | 제약 |
|---|---|---|---|
| 이미지ID | `id` | bigint | PK |
| 공고ID | `posting_id` | bigint | NOT NULL, FK → posting |
| 순서 | `seq` | smallint | NOT NULL, 1 이상, UNIQUE(posting_id, seq) |
| 이미지 주소 | `url` | text | NOT NULL, 원본 서버 주소 — 웹은 이 주소로 띄운다 |
| 남김 여부 | `kept` | boolean | 판정 전이면 비움 |

### ② 추출 결과

**추출 실행 `extraction_run`**
| 한글 | 영어 | 자료형 | 제약 |
|---|---|---|---|
| 실행ID | `id` | bigint | PK |
| 공고ID | `posting_id` | bigint | NOT NULL, FK → posting |
| 모델 | `model` | text | NOT NULL |
| 프롬프트 버전 | `prompt_version` | text | NOT NULL |
| 사전 판 | `dict_version` | text | NOT NULL, 사전 내용 지문 12자리(2026-10-31 전 결과는 0.1.1 같은 번호) |
| 입력 해시 | `input_hash` | char(64) | NOT NULL |
| 입력 토큰 | `input_tokens` | integer | NOT NULL, 0 이상 |
| 출력 토큰 | `output_tokens` | integer | NOT NULL, 0 이상 |
| 비용 | `cost_usd` | numeric(10,6) | NOT NULL, 0 이상 |
| 다시 부름 | `retried` | boolean | NOT NULL, 기본값 false |
| 확인 필요 사유 | `review_reasons` | jsonb | NOT NULL, 기본값 `[]`, 목록이어야 함 |
| 확인 결과 | `review_result` | text | 정상/제외/다시, 안 봤으면 비움 |
| 피드백 | `review_feedback` | text | 다시일 때 꼭 채움(빈칸만이면 안 됨) |
| 확인 시각 | `reviewed_at` | timestamptz | 확인 결과와 함께 채움(둘 다 있거나 둘 다 비거나) |
| 표준화 전 답 | `llm_output_raw` | jsonb | 2026-10-27 이전 결과는 비어 있음(그 뒤로는 항상 채움) |
| 현재 사용 | `is_current` | boolean | NOT NULL, 기본값 false, **공고마다 최대 하나** |
| 실행 시각 | `run_at` | timestamptz | NOT NULL, 기본값 지금 |

확인 필요 사유는 `[{"검사": 1, "내용": "경력 조건 '신입 · 경력' / 만든 자리: 신입만"}]` 모양으로 넣는다. 검사 번호는 1(신입·경력), 2(모집 직무), 3(빈 내용)이다.

사람 검토(2026-11-24 사용자 결정)는 관리자 페이지에서 현재 결과를 보고 셋 중 하나를 고른다.

| 확인 결과 | 뜻 | 그 뒤 |
|---|---|---|
| 정상 | 결과가 맞음 | 검토 목록에서 빠진다. 공고가 수정되면 평소처럼 다시 추출한다. |
| 제외 | 이 공고는 다루지 않음 | 수정돼도 다시 추출하지 않고, 변경·마감 확인도 하지 않는다. 웹에 보이지 않는다. |
| 다시 | 피드백을 적어 재추출 | 다음 ① 매일 수집 때 피드백을 LLM 입력 끝에 붙여 다시 추출한다. 새 결과가 현재 사용이 되고, 옛 결과는 '다시'와 피드백을 단 채 남는다. 마감된 공고는 다시 추출하지 않는다. |

- 검토 목록: 현재 사용이고, 확인 필요 사유가 있고, 확인 결과가 빈 결과(부분 색인 `extraction_run_review_queue`).
- 팀원(`team`)은 이 표를 읽기만 하되 `review_result`, `review_feedback`, `reviewed_at` 세 칸만 쓸 수 있다.

```sql
UPDATE extraction_run SET review_result = '다시', review_feedback = '공통지원요건은 자리가 아님. 자리는 백엔드 1개', reviewed_at = now()
WHERE id = 981 AND is_current AND review_result IS NULL;   -- 아직 아무도 안 본 현재 결과만(둘이 동시에 눌러도 한 번만)
```

**모집 단위 `recruit_unit`**
| 한글 | 영어 | 자료형 | 제약 |
|---|---|---|---|
| 단위ID | `id` | bigint | PK |
| 실행ID | `run_id` | bigint | NOT NULL, FK → extraction_run |
| 순서 | `seq` | smallint | NOT NULL, UNIQUE(run_id, seq) |
| 이름 | `name` | text | NOT NULL |
| IT 직무 | `is_it` | boolean | NOT NULL |
| 직무 | `job` | text | 백엔드/데이터 엔지니어/그 외, 비면 아직 모름 |
| 경력 구분 | `career` | text | NOT NULL, 신입/경력/신입·경력/언급없음 |
| 연수 | `years_text` | text | NOT NULL, 기본값 '' |
| 최소 연수 | `min_years` | smallint | 0~50 |
| 최대 연수 | `max_years` | smallint | 0~50, 최소 연수 이상 |

**항목 `unit_item`**
| 한글 | 영어 | 자료형 | 제약 |
|---|---|---|---|
| 항목ID | `id` | bigint | PK |
| 단위ID | `unit_id` | bigint | NOT NULL, FK → recruit_unit |
| 칸 | `category` | text | NOT NULL, 필수/우대/업무/기타 |
| 순서 | `seq` | smallint | NOT NULL, UNIQUE(unit_id, category, seq) |
| 개조식 한 줄 | `text` | text | NOT NULL |
| 근거 | `quote` | text | NOT NULL |

**요건 `requirement`**
| 한글 | 영어 | 자료형 | 제약 |
|---|---|---|---|
| 요건ID | `id` | bigint | PK |
| 항목ID | `item_id` | bigint | NOT NULL, FK → unit_item |
| 능력ID | `capability_id` | bigint | NOT NULL, FK → capability |
| 기타 이름 | `other_name` | text | NOT NULL, 기본값 '' |
| 관계 | `relation` | text | NOT NULL, 예시/택1/모두/능력만 |

**요건 기술 `requirement_tech`**
| 한글 | 영어 | 자료형 | 제약 |
|---|---|---|---|
| 요건기술ID | `id` | bigint | PK |
| 요건ID | `requirement_id` | bigint | NOT NULL, FK → requirement |
| 기술ID | `tech_id` | bigint | FK → tech, 사전에 없으면 비움 |
| 적힌 이름 | `written_name` | text | NOT NULL |

### ③ 표준화 사전

**능력 `capability`** · **기술 `tech`**
| 한글 | 영어 | 자료형 | 제약 |
|---|---|---|---|
| 능력ID / 기술ID | `id` | bigint | PK |
| 이름 | `name` | text | NOT NULL, UNIQUE |
| 묶음 (능력만) | `group_name` | text | (`group`은 SQL 예약어라 피함) |
| 상위 능력ID / 상위 기술ID | `parent_id` | bigint | FK → 같은 표, 자기 자신은 안 됨 |
| 별칭 목록 | `aliases` | text[] | NOT NULL, 기본값 빈 목록 |
| 사용 여부 | `is_active` | boolean | NOT NULL, 기본값 true |

**기술-능력 `tech_capability`**
| 한글 | 영어 | 자료형 | 제약 |
|---|---|---|---|
| 기술ID | `tech_id` | bigint | PK, FK → tech |
| 능력ID | `capability_id` | bigint | PK, FK → capability |
| 대표 능력 | `is_primary` | boolean | NOT NULL, 기본값 false, **기술마다 최대 하나**(부분 UNIQUE 색인 `tech_capability_one_primary`) |

대표 능력: LLM이 `기타: RDS`처럼 기술 이름을 능력 자리에 적으면 그 기술의 대표 능력으로 잇는다. 대표가 없으면 능력ID가 가장 작은 것을 쓴다.

**스킬이 아닌 낱말 `exclude_word`**
| 한글 | 영어 | 자료형 | 제약 |
|---|---|---|---|
| 낱말ID | `id` | bigint | PK |
| 낱말 | `word` | text | NOT NULL, UNIQUE(kind, word) |
| 종류 | `kind` | text | NOT NULL, LLM 모델/기술 아님/일반 낱말 |

`LLM 모델`은 이름 안에 들어 있으면 뺀다(예: `claude` → `Claude Code`도 뺌). 단 사전에 있는 기술·능력 이름과 **정확히 같으면** 기술로 본다(예: `llama`가 있어도 `LlamaIndex`는 기술, 2026-11-01). `기술 아님`은 직무명 등, `일반 낱말`은 낱말만 빼고 요건은 남긴다. 비교는 대소문자·공백을 무시한다.

**사전 판 `dictionary_version`**
| 한글 | 영어 | 자료형 | 제약 |
|---|---|---|---|
| 사전 판 | `version` | text | PK, 사전 내용 지문 12자리 |
| 처음 쓴 시각 | `first_used_at` | timestamptz | NOT NULL, 기본값 지금 |

추출 결과를 저장할 때 그 결과가 쓴 사전 판을 한 줄 남긴다(같은 판은 한 줄). 2026-10-31 전에는 'JSON → DB 동기화 기록'이었다(`synced_at`, 판 `0.1.1`).

### ④ 사전 변경 기록

**사전 변경 기록 `dictionary_change`**
| 한글 | 영어 | 자료형 | 제약 |
|---|---|---|---|
| 기록ID | `id` | bigint | PK |
| 바꾼 시각 | `changed_at` | timestamptz | NOT NULL, 기본값 지금 |
| 바꾼 사람 | `changed_by` | text | NOT NULL, DB 접속 계정(`session_user` — 팀원은 접속 뒤 `team` 역할이 되므로) |
| 표 | `table_name` | text | NOT NULL, capability/tech/tech_capability/exclude_word |
| 동작 | `action` | text | NOT NULL, 넣기/고치기/지우기 |
| 예전 값 | `old_row` | jsonb | 줄 전체, 넣기면 비움 |
| 새 값 | `new_row` | jsonb | 줄 전체, 지우기면 비움 |

- 사전 표 4개에 트리거 `dictionary_change_log`(줄마다)를 걸었다. 누가 어떤 도구로 고치든 남는다. 값이 그대로인 고치기는 남기지 않는다.
- 트리거 함수는 주인(`career`) 권한으로 돈다(`SECURITY DEFINER`). 팀원은 기록 표를 **읽기만** 한다(지우거나 고칠 수 없음).
- `TRUNCATE`는 줄마다 걸리는 트리거를 거치지 않아 기록이 빠지므로, 사전 표에서는 트리거 `dictionary_no_truncate`로 막았다(`DELETE`를 씀).

**팀원이 사전을 고치는 예** (RDS에 각자 계정으로 접속해 SQL로)
```sql
-- 별칭 더하기: 'Springboot 3' 도 Spring Boot 로
UPDATE tech SET aliases = aliases || '{Springboot 3}' WHERE name = 'Spring Boot';

-- 새 기술 넣고 능력에 잇기(대표 능력 표시)
INSERT INTO tech (name, aliases) VALUES ('Bun', '{번}');
INSERT INTO tech_capability (tech_id, capability_id, is_primary)
SELECT t.id, c.id, true FROM tech t, capability c WHERE t.name = 'Bun' AND c.name = '백엔드 프레임워크';

-- 그만 쓰기(지우지 않고 끔 — 추출 결과가 가리키고 있으면 지우기는 막힘)
UPDATE tech SET is_active = false WHERE name = 'Bun';

-- 누가 언제 무엇을 바꿨나
SELECT changed_at, changed_by, table_name, action, old_row, new_row FROM dictionary_change ORDER BY id DESC LIMIT 20;
```
고친 사전은 다음 추출부터 쓰인다(이미 뽑은 결과는 다시 맞추지 않음). 사전이 통째로 망가지면(사용 중인 능력 0개, `기타` 능력 없음) 그날 추출이 멈추고 Slack 실패 알림에 이유가 온다. 별칭이 두 기술에 겹치는 정도는 추출을 계속하고 결과 알림에 "사전 확인 필요"로 온다.

### ⑤ 회사에 맞춘 평가

**회사 정보 `company_profile`** (회사마다 하나)
| 한글 | 영어 | 자료형 | 제약 |
|---|---|---|---|
| 회사ID | `company_id` | bigint | PK, FK → company (회사를 지우면 함께 지워짐) |
| 찾음 여부 | `found` | boolean | NOT NULL, 이 회사가 맞다고 확신할 수 없거나 정보가 없으면 거짓 |
| 사업 요약 | `summary` | text | NOT NULL, 기본값 '', 무엇을 만들거나 파는지·주요 고객·규모 2~3문장. **찾음 여부가 참이면 비울 수 없고, 거짓이면 빈 글** |
| 출처 주소 목록 | `sources` | text[] | NOT NULL, 기본값 '{}', 근거로 쓴 웹 주소 1~3개 |
| 모델 | `model` | text | NOT NULL |
| 지시문 판 | `prompt_version` | text | NOT NULL, 지시문 지문 12자리 |
| 검색 시각 | `searched_at` | timestamptz | NOT NULL, 기본값 지금 |

**더 볼 쪽 `posting_focus`** (공고마다 최대 3줄)
| 한글 | 영어 | 자료형 | 제약 |
|---|---|---|---|
| 공고ID | `posting_id` | bigint | NOT NULL, FK → posting, **PK(posting_id, seq)** |
| 순서 | `seq` | smallint | NOT NULL, 1~3, 중요한 순 |
| 실행ID | `run_id` | bigint | NOT NULL, FK → extraction_run, 만들 때 본 추출 실행. 현재 사용이 아니면 공고가 다시 추출된 뒤의 옛 결과 |
| 더 볼 쪽 | `focus` | text | NOT NULL, 빈 글 X, 15자 안팎(예: 쿠폰 중복 발급 막기) |
| 기준 한 줄 | `criterion` | text | NOT NULL, 빈 글 X, GitHub 코드를 보고 예/아니오로 판단하는 '~하는 코드를 짜 봤나' |
| 이유 | `reason` | text | NOT NULL, 회사가 ~해서 → 이 직무는 ~ |
| 회사 근거 | `company_quote` | text | NOT NULL, 회사 정보 요약에 그대로 있는 구절 |
| 공고 근거 | `posting_quote` | text | NOT NULL, 공고 업무·필수·우대 줄에 그대로 있는 구절 |
| 모델 | `model` | text | NOT NULL |
| 지시문 판 | `prompt_version` | text | NOT NULL |
| 만든 시각 | `created_at` | timestamptz | NOT NULL, 기본값 지금 |

- 2026-12-01 더함(사용자 결정, 교수님 피드백 "공고 특화 능력치"): 직무 기본기는 카테고리 LV 로 그대로 재고, 회사 사업 × 공고 직무 때문에 **특히 더 확인할 것**을 공고마다 적는다. 기술 목록은 넘기지 않고, 지원자 쪽(lv-stat)이 '기준 한 줄'을 보고 GitHub 코드에서 직접 확인한다.
- 만드는 법(`company_focus.py`): 회사마다 웹 검색 한 번(채용 사이트 기업정보는 쓰지 않음) → 공고마다 LLM 이 더 볼 쪽과 근거 구절 2개(회사 소개·공고)를 낸다 → **코드가 두 구절이 실제로 있는지 확인**하고, 없거나 앞 항목과 같은 회사 구절이면 버린다. 회사 정보가 없으면 0줄. 4개 이상은 억지 항목이 섞여 최대 3개(사용자 결정).
- 줄이 없는 공고는 '아직 안 함'과 '했는데 0개'를 이 표만으로는 가르지 않는다(회사 정보의 찾음 여부로 일부 알 수 있음).
- 2026-12-01 첫 결과(진행 중 백엔드·데이터 공고 979개, 회사 703곳): 회사 정보 찾음 618곳, 더 볼 쪽 1,840줄(공고 781개 — 1줄 37 · 2줄 429 · 3줄 315). 팀원은 두 표를 읽기만 한다. `db/migrations/012_company_focus.sql`.

## 업무규칙을 어디서 지키나

| 업무규칙 | 지키는 곳 |
|---|---|
| 같은 공고는 한 번만 | DB: `UNIQUE(site, site_posting_no)` |
| 공고마다 현재 사용 실행은 최대 하나 | DB: 부분 UNIQUE 색인 `extraction_run_one_current` |
| 경력 구분·칸·관계·상태 같은 정해진 값 | DB: `CHECK` |
| 결과가 가리키는 능력·기술은 지우지 않음 | DB: FK `ON DELETE RESTRICT` (그만 쓸 때는 `is_active=false`) |
| 기술마다 대표 능력은 최대 하나 | DB: 부분 UNIQUE 색인 `tech_capability_one_primary` |
| 사전을 바꾸면 기록이 남음 | DB: 트리거 `dictionary_change_log`, `TRUNCATE` 막음 |
| 스킬이 아닌 낱말(기술 아님·일반 낱말)이 사용 중인 기술·능력 이름을 가리지 않음 | DB: 트리거 `dictionary_no_hidden_name` (넣거나 고칠 때 오류로 알림) |
| 확인 결과와 확인 시각은 함께 | DB: `CHECK` |
| 확인 결과가 '다시'면 피드백이 있어야 함 | DB: `CHECK extraction_run_review_feedback_check` |
| 팀원은 추출 실행의 검토 칸 세 개만 씀 | DB: 칸 단위 권한 `GRANT UPDATE (review_result, review_feedback, reviewed_at)` |
| '다시'는 다음 ① 때 다시 추출, '제외'는 변경·마감 확인 안 함 | 파이프라인 코드 (`db_queries.pending_postings`, `open_postings`) |
| 0~3년 공고만 수집, 교육생 제외 | 수집 코드 (`sample_random.py`의 `min_years`) |
| 원본 해시가 바뀌면 다시 추출 | 수정 확인 코드 (아직 없음) |
| IT 아닌 자리는 항목 없음 | 저장 코드 (`it_job=false`면 빈 목록) |
| 백엔드·데이터 엔지니어가 아닌 자리('그 외')는 항목 없음 (2026-11-12 결정) | 추출 코드 `guard`·저장 코드 (`target_job`) |
| "능력만"이면 요건 기술 없음 | 저장 코드 |
| 기타 이름은 능력이 '기타'일 때만 | 저장 코드 |

표 하나만 보고 판단할 수 없는 규칙은 저장 코드에서 지킨다. 다른 표를 함께 봐야 해서 `CHECK`로는 막을 수 없다.

## 지울 때

| 지우는 것 | 결과 |
|---|---|
| 추출 실행 | 그 아래 모집 단위 → 항목 → 요건 → 요건 기술이 **함께 지워짐** (CASCADE) |
| 공고 | 공고 이미지와 추출 실행(과 그 아래), 더 볼 쪽이 함께 지워짐 |
| 추출 실행 (더 볼 쪽이 가리키는) | 그 실행으로 만든 더 볼 쪽이 함께 지워짐 |
| 회사 | 공고가 있으면 **막힘** (RESTRICT), 회사 정보는 함께 지워짐 |
| 능력·기술 | 결과가 가리키고 있으면 **막힘**. 대신 사용 여부를 false로 |

## 색인

PostgreSQL은 FK 칸에 색인을 자동으로 만들지 않는다. 그래서 자주 잇는 칸에 색인을 만들었다.

| 색인 | 쓰임 |
|---|---|
| FK 칸 전부 (`company_id`, `posting_id`, `run_id`, …) | 표 잇기(JOIN) |
| `posting (status, last_checked_at)` | 3일마다 수정 확인할 공고 고르기 |
| `requirement (capability_id)`, `requirement_tech (tech_id)` | 능력별·기술별 통계와 매칭 |
| `extraction_run_review_queue` (부분 색인) | 사람이 확인할 목록 (확인 필요 사유가 있고 확인 결과가 빔) |
| `capability/tech (aliases)` GIN | 별칭으로 찾기 ("스프링 부트" → Spring Boot) |
| `dictionary_change (changed_at)` | 최근 사전 변경 보기 |
| `posting_focus (run_id)` | 옛 결과(현재 사용이 아닌 실행) 찾기 |

## 시험 결과 (2026-10-27)

| 시험 | 결과 |
|---|---|
| `schema.sql` 실행 | 오류 없음, 표 12개 |
| 지어낸 공고 1건 넣기 (공고 → 실행 → 자리 → 한 줄 → 요건 → 요건 기술) | 정상 |
| 사전에 없는 기술(기술ID 비움) 넣기 | 허용 |
| 같은 공고 두 번 넣기 | 막힘 |
| 현재 사용 실행을 공고에 둘 | 막힘 |
| 정해진 값이 아닌 경력 구분('주니어') | 막힘 |
| 결과가 가리키는 능력 지우기 | 막힘 |
| 확인 결과만 있고 확인 시각 없음 | 막힘 |
| 최소 연수 > 최대 연수 | 막힘 |
| 현재 사용이 아닌 실행 여러 개 (재추출 기록) | 허용 |
| 추출 실행 지우기 | 아래 데이터 함께 지워짐, 능력은 그대로 |

## 넣는 코드

[`db_load.py`](../db_load.py)가 이 표들을 채운다(사용법은 [README](../README.md#실행)).
- 시험(2026-10-27, 시험용 PostgreSQL 17, sample3):
  - 공고 20 · 이미지 21 · 추출 실행 19 · 자리 39 · 한 줄 307 · 요건 305 · 요건 기술 170. JSON에서 센 값과 같다.
  - 같은 것을 다시 넣으면 새로 들어가는 것이 0건이다.
  - (2026-10-31까지) 사전에서 기술을 빼고 동기화하면 그 기술은 지워지지 않고 사용 여부만 false가 되었다. 지금은 사전 원본이 DB라 동기화가 없다.

## 통계

**공고 기준**으로 센다(2026-10-27 결정). 공고 하나에 자리가 여러 개여도 1로 친다. 예: "필수에 '관계형 DB'가 나온 공고 수".

```sql
SELECT c.name, count(DISTINCT e.posting_id) AS 공고수
FROM extraction_run e
JOIN recruit_unit u ON u.run_id = e.id AND u.job IN ('백엔드', '데이터 엔지니어')
JOIN unit_item i    ON i.unit_id = u.id AND i.category = '필수'
JOIN requirement r  ON r.item_id = i.id
JOIN capability c   ON c.id = r.capability_id
WHERE e.is_current AND c.name <> '기타'
GROUP BY c.name ORDER BY 공고수 DESC;
```

## 남은 일

- **영어 이름:** BE 팀과 이름 규칙을 맞춘다.
- **3일마다 수정 확인:** Airflow DAG를 짤 때 만든다. 공고를 다시 받아 `content_hash`로 비교하고, 바뀐 공고만 다시 추출한다.
- **통계용 조회(view):** 통계 화면을 만들 때 위 SQL을 바탕으로 만든다.

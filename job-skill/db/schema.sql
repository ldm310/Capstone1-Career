-- 채용공고 역량 추출 DB (PostgreSQL 17)
-- 논리 설계: docs/erd.png · 물리 설계 설명: docs/physical-design.md
-- 표·칸의 한글 이름은 COMMENT 로 DB 안에도 남긴다.
-- 모든 표는 기본 스키마 public 에 만든다. BE 표도 같은 곳에 두고 바로 조인한다(BE 표 이름은 이 표들과 겹치지 않게).
--
-- 구역
--   ① 수집        company, posting, posting_image
--   ② 추출 결과    extraction_run, recruit_unit, unit_item, requirement, requirement_tech
--   ③ 표준화 사전  capability, tech, tech_capability, exclude_word, dictionary_version
--   ④ 사전 변경 기록 dictionary_change (사전 표 4개에 트리거)

BEGIN;

SET LOCAL search_path TO public;   -- 아래 표·색인은 모두 public 안에 만들어진다

-- ============================================================ ③ 표준화 사전
-- 결과가 사전을 가리키므로 사전부터 만든다. 사전의 원본은 DB — 팀원이 SQL 로 고치고, 바뀐 줄은 dictionary_change 에 남는다.
-- 빈 DB 는 db/seed_dictionary.sql(db_load.py export-dict 로 DB 에서 내려받은 것)로 채운다.

CREATE TABLE capability (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name         text    NOT NULL UNIQUE,
    group_name   text,
    parent_id    bigint  REFERENCES capability (id) ON DELETE RESTRICT,
    aliases      text[]  NOT NULL DEFAULT '{}',
    is_active    boolean NOT NULL DEFAULT true,
    CHECK (parent_id IS NULL OR parent_id <> id)
);
COMMENT ON TABLE  capability            IS '능력';
COMMENT ON COLUMN capability.id         IS '능력ID';
COMMENT ON COLUMN capability.name       IS '이름 (예: 관계형 DB, 기타)';
COMMENT ON COLUMN capability.group_name IS '묶음 (예: 데이터)';
COMMENT ON COLUMN capability.parent_id  IS '상위 능력ID (예: 관계형 DB -> 데이터베이스)';
COMMENT ON COLUMN capability.aliases    IS '별칭 목록 (예: RDBMS, RDB)';
COMMENT ON COLUMN capability.is_active  IS '사용 여부 (사전에서 빠지면 false, 지우지 않음)';

CREATE TABLE tech (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name         text    NOT NULL UNIQUE,
    parent_id    bigint  REFERENCES tech (id) ON DELETE RESTRICT,
    aliases      text[]  NOT NULL DEFAULT '{}',
    is_active    boolean NOT NULL DEFAULT true,
    CHECK (parent_id IS NULL OR parent_id <> id)
);
COMMENT ON TABLE  tech           IS '기술';
COMMENT ON COLUMN tech.id        IS '기술ID';
COMMENT ON COLUMN tech.name      IS '이름 (예: Spring Boot)';
COMMENT ON COLUMN tech.parent_id IS '상위 기술ID (예: EC2 -> AWS)';
COMMENT ON COLUMN tech.aliases   IS '별칭 목록 (예: 스프링 부트)';
COMMENT ON COLUMN tech.is_active IS '사용 여부 (사전에서 빠지면 false, 지우지 않음)';

CREATE TABLE tech_capability (
    tech_id       bigint  NOT NULL REFERENCES tech (id) ON DELETE CASCADE,
    capability_id bigint  NOT NULL REFERENCES capability (id) ON DELETE CASCADE,
    is_primary    boolean NOT NULL DEFAULT false,
    PRIMARY KEY (tech_id, capability_id)
);
COMMENT ON TABLE  tech_capability               IS '기술-능력 (MySQL -> 관계형 DB)';
COMMENT ON COLUMN tech_capability.tech_id       IS '기술ID';
COMMENT ON COLUMN tech_capability.capability_id IS '능력ID';
COMMENT ON COLUMN tech_capability.is_primary    IS '대표 능력 (기술마다 최대 하나, LLM 이 ''기타: RDS''처럼 적으면 이 능력으로 잇는다. 없으면 능력ID 가 가장 작은 것)';

CREATE TABLE exclude_word (
    id    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    word  text NOT NULL CONSTRAINT exclude_word_word_not_blank CHECK (btrim(word) <> ''),   -- 빈 낱말은 모든 이름에 들어 있음
    kind  text NOT NULL CHECK (kind IN ('LLM 모델', '기술 아님', '일반 낱말')),
    UNIQUE (kind, word)
);
COMMENT ON TABLE  exclude_word      IS '스킬이 아닌 낱말 (대소문자·공백 무시)';
COMMENT ON COLUMN exclude_word.id   IS '낱말ID';
COMMENT ON COLUMN exclude_word.word IS '낱말 (예: Claude, CTO, AI)';
COMMENT ON COLUMN exclude_word.kind IS '종류 (LLM 모델 = 이름 안에 들어 있으면 뺌 / 기술 아님 = 직무명 등 / 일반 낱말 = 낱말만 빼고 요건은 남김)';

CREATE TABLE dictionary_version (
    version        text        PRIMARY KEY,
    first_used_at  timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE  dictionary_version               IS '사전 판 (추출에 쓰인 사전 지문과 처음 쓴 시각)';
COMMENT ON COLUMN dictionary_version.version       IS '사전 판 (사전 내용 지문 12자리, 2026-10-31 전에는 0.1.1 같은 번호)';
COMMENT ON COLUMN dictionary_version.first_used_at IS '처음 쓴 시각';

-- ============================================================ ④ 사전 변경 기록
-- 사전 표 4개에 줄이 바뀔 때마다 트리거가 남긴다(누가 어떤 도구로 고치든). 팀원은 읽기만 한다.

CREATE TABLE dictionary_change (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    changed_at  timestamptz NOT NULL DEFAULT now(),
    changed_by  text        NOT NULL,
    table_name  text        NOT NULL CHECK (table_name IN ('capability', 'tech', 'tech_capability', 'exclude_word')),
    action      text        NOT NULL CHECK (action IN ('넣기', '고치기', '지우기')),
    old_row     jsonb,
    new_row     jsonb
);
COMMENT ON TABLE  dictionary_change            IS '사전 변경 기록';
COMMENT ON COLUMN dictionary_change.id         IS '기록ID';
COMMENT ON COLUMN dictionary_change.changed_at IS '바꾼 시각';
COMMENT ON COLUMN dictionary_change.changed_by IS '바꾼 사람 (DB 접속 계정, 예: dongmin / 파이프라인은 career)';
COMMENT ON COLUMN dictionary_change.table_name IS '표';
COMMENT ON COLUMN dictionary_change.action     IS '동작 (넣기/고치기/지우기)';
COMMENT ON COLUMN dictionary_change.old_row    IS '예전 값 (줄 전체, 넣기면 비움)';
COMMENT ON COLUMN dictionary_change.new_row    IS '새 값 (줄 전체, 지우기면 비움)';

-- 팀원(team)은 기록 표에 쓸 권한이 없으므로 주인(career) 권한으로 남긴다. 팀원이 public 에 만든 함수가 끼어들지 않게
-- pg_catalog 를 먼저 찾고 기록 표는 public. 을 붙여 부른다. 바꾼 사람은 접속 계정(session_user — 팀원은 접속 뒤 team 이 됨).
CREATE FUNCTION log_dictionary_change() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_TABLE_SCHEMA <> 'public' THEN   -- 임시 표 등에 이 함수를 걸어 가짜 기록을 넣지 못하게
        RAISE EXCEPTION '사전 변경 기록은 public 의 사전 표에서만 남깁니다(%.%)', TG_TABLE_SCHEMA, TG_TABLE_NAME;
    END IF;
    IF TG_OP = 'UPDATE' AND to_jsonb(OLD) = to_jsonb(NEW) THEN
        RETURN NULL;   -- 값이 그대로인 고치기는 남기지 않는다
    END IF;
    INSERT INTO public.dictionary_change (changed_by, table_name, action, old_row, new_row)
    VALUES (session_user, TG_TABLE_NAME,
            CASE TG_OP WHEN 'INSERT' THEN '넣기' WHEN 'UPDATE' THEN '고치기' ELSE '지우기' END,
            CASE WHEN TG_OP <> 'INSERT' THEN to_jsonb(OLD) END,
            CASE WHEN TG_OP <> 'DELETE' THEN to_jsonb(NEW) END);
    RETURN NULL;
END $$;

-- TRUNCATE 는 줄마다 걸리는 트리거를 거치지 않아 기록이 빠진다 → 막는다.
CREATE FUNCTION block_dictionary_truncate() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    RAISE EXCEPTION '사전 표는 TRUNCATE 할 수 없습니다(변경 기록이 남지 않음). DELETE 를 쓰세요.';
END $$;

CREATE TRIGGER dictionary_change_log AFTER INSERT OR UPDATE OR DELETE ON capability
    FOR EACH ROW EXECUTE FUNCTION log_dictionary_change();
CREATE TRIGGER dictionary_change_log AFTER INSERT OR UPDATE OR DELETE ON tech
    FOR EACH ROW EXECUTE FUNCTION log_dictionary_change();
CREATE TRIGGER dictionary_change_log AFTER INSERT OR UPDATE OR DELETE ON tech_capability
    FOR EACH ROW EXECUTE FUNCTION log_dictionary_change();
CREATE TRIGGER dictionary_change_log AFTER INSERT OR UPDATE OR DELETE ON exclude_word
    FOR EACH ROW EXECUTE FUNCTION log_dictionary_change();
CREATE TRIGGER dictionary_no_truncate BEFORE TRUNCATE ON capability
    FOR EACH STATEMENT EXECUTE FUNCTION block_dictionary_truncate();
CREATE TRIGGER dictionary_no_truncate BEFORE TRUNCATE ON tech
    FOR EACH STATEMENT EXECUTE FUNCTION block_dictionary_truncate();
CREATE TRIGGER dictionary_no_truncate BEFORE TRUNCATE ON tech_capability
    FOR EACH STATEMENT EXECUTE FUNCTION block_dictionary_truncate();
CREATE TRIGGER dictionary_no_truncate BEFORE TRUNCATE ON exclude_word
    FOR EACH STATEMENT EXECUTE FUNCTION block_dictionary_truncate();

-- 스킬이 아닌 낱말('기술 아님'·'일반 낱말')이 사용 중인 기술·능력의 이름·별칭과 같으면 막는다(대소문자·공백 무시).
-- 같으면 그 이름이 영영 잡히지 않는다(2026-11-01 사용자 결정). 'LLM 모델' 낱말은 정확히 같은 이름을 가리지 않아 막지 않는다.
CREATE FUNCTION block_hidden_dictionary_name() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE hit text;
BEGIN
    IF TG_TABLE_NAME = 'exclude_word' THEN
        IF NEW.kind IN ('기술 아님', '일반 낱말') THEN
            SELECT x.name INTO hit
            FROM (SELECT name, aliases FROM public.tech WHERE is_active
                  UNION ALL SELECT name, aliases FROM public.capability WHERE is_active) x
            WHERE lower(regexp_replace(NEW.word, '\s+', '', 'g'))
                  IN (SELECT lower(regexp_replace(a, '\s+', '', 'g')) FROM unnest(x.name || x.aliases) a WHERE a IS NOT NULL)
            LIMIT 1;
            IF hit IS NOT NULL THEN
                RAISE EXCEPTION '낱말 ''%'' 이 사전의 ''%'' 을 가립니다(그 이름이 잡히지 않음). 먼저 그쪽을 끄거나 별칭을 고치세요.', NEW.word, hit;
            END IF;
        END IF;
    ELSIF NEW.is_active THEN
        SELECT w.word || ' (' || w.kind || ')' INTO hit
        FROM public.exclude_word w
        WHERE w.kind IN ('기술 아님', '일반 낱말')
          AND lower(regexp_replace(w.word, '\s+', '', 'g'))
              IN (SELECT lower(regexp_replace(a, '\s+', '', 'g')) FROM unnest(NEW.name || NEW.aliases) a WHERE a IS NOT NULL)
        LIMIT 1;
        IF hit IS NOT NULL THEN
            RAISE EXCEPTION '''%'' 의 이름·별칭이 스킬이 아닌 낱말 % 과 같아 잡히지 않습니다. 먼저 exclude_word 에서 지우세요.', NEW.name, hit;
        END IF;
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER dictionary_no_hidden_name BEFORE INSERT OR UPDATE ON capability
    FOR EACH ROW EXECUTE FUNCTION block_hidden_dictionary_name();
CREATE TRIGGER dictionary_no_hidden_name BEFORE INSERT OR UPDATE ON tech
    FOR EACH ROW EXECUTE FUNCTION block_hidden_dictionary_name();
CREATE TRIGGER dictionary_no_hidden_name BEFORE INSERT OR UPDATE ON exclude_word
    FOR EACH ROW EXECUTE FUNCTION block_hidden_dictionary_name();

-- ============================================================ ① 수집

CREATE TABLE company (
    id    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name  text NOT NULL UNIQUE
);
COMMENT ON TABLE  company      IS '회사';
COMMENT ON COLUMN company.id   IS '회사ID';
COMMENT ON COLUMN company.name IS '회사 이름 (사람인 표기 그대로)';

CREATE TABLE posting (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    company_id        bigint      NOT NULL REFERENCES company (id) ON DELETE RESTRICT,
    site              text        NOT NULL DEFAULT '사람인',
    site_posting_no   text        NOT NULL,
    title             text        NOT NULL,
    site_job_category text,
    career_condition  text,
    min_years         smallint    CHECK (min_years BETWEEN 0 AND 50),
    employment_type   text,
    kind              text        NOT NULL CHECK (kind IN ('글', '이미지', '섞임')),
    status            text        NOT NULL DEFAULT '진행' CHECK (status IN ('진행', '마감')),
    deadline          date,
    body_html         text,
    raw_hash          char(64)    NOT NULL,
    collected_at      timestamptz NOT NULL DEFAULT now(),
    last_checked_at   timestamptz NOT NULL DEFAULT now(),
    recheck_due       boolean     NOT NULL DEFAULT false,
    skill_categories  text[]      CHECK (skill_categories <@ ARRAY['L', 'B', 'D', 'E', 'O', 'F', 'A']::text[]),
    UNIQUE (site, site_posting_no)
);
COMMENT ON TABLE  posting                   IS '공고';
COMMENT ON COLUMN posting.id                IS '공고ID';
COMMENT ON COLUMN posting.company_id        IS '회사ID';
COMMENT ON COLUMN posting.site              IS '사이트 (사람인)';
COMMENT ON COLUMN posting.site_posting_no   IS '사이트 공고번호 (사람인 rec_idx)';
COMMENT ON COLUMN posting.title             IS '제목';
COMMENT ON COLUMN posting.site_job_category IS '사람인 직무 분류 (예: 백엔드)';
COMMENT ON COLUMN posting.career_condition  IS '경력 조건 (사람인 요약 칸 그대로, 예: 신입 · 경력)';
COMMENT ON COLUMN posting.min_years         IS '최소 요구 연수 (0~3만 수집, 모르면 비움)';
COMMENT ON COLUMN posting.employment_type   IS '고용 형태 (예: 정규직)';
COMMENT ON COLUMN posting.kind              IS '공고 형태 (글/이미지/섞임)';
COMMENT ON COLUMN posting.status            IS '상태 (진행/마감)';
COMMENT ON COLUMN posting.deadline          IS '마감일 (상시채용이면 비움)';
COMMENT ON COLUMN posting.body_html         IS '본문 HTML (사람인 본문 칸, 스크립트 등은 뺌, 이미지 주소는 전체 주소 — 웹 상세 화면용. 본문이 없으면 비움)';
COMMENT ON COLUMN posting.raw_hash          IS '원본 해시 (보이는 글에서 띄어쓰기·줄바꿈을 지우고 만든 SHA-256)';
COMMENT ON COLUMN posting.collected_at      IS '수집 시각';
COMMENT ON COLUMN posting.last_checked_at   IS '마지막 확인 시각 (3일마다 수정 확인)';
COMMENT ON COLUMN posting.recheck_due       IS '다시 확인할 공고 (''수정''으로 골랐는데 아직 확인·다시 저장을 못 함 — 사람인 수정 표시가 하루 뒤 사라져도 다음 날 다시 고른다)';
COMMENT ON COLUMN posting.skill_categories  IS '기술 카테고리 (팀원 7개판 코드 목록: L 프로그래밍·CS 기초/B 백엔드 개발/D 데이터베이스/E 데이터 엔지니어링·분석/O 인프라·배포·운영/F 프론트엔드·앱 개발/A AI 기술 — 현재 추출 결과의 필수·우대 줄에서 모음, 비면(NULL) 안 붙임(그 외 자리만 있는 공고·아직 처리 전), {}면 백엔드·데이터 공고인데 붙일 기술 없음)';

CREATE TABLE posting_image (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    posting_id  bigint   NOT NULL REFERENCES posting (id) ON DELETE CASCADE,
    seq         smallint NOT NULL CHECK (seq >= 1),
    url         text     NOT NULL,
    kept        boolean,
    UNIQUE (posting_id, seq)
);
COMMENT ON TABLE  posting_image            IS '공고 이미지';
COMMENT ON COLUMN posting_image.id         IS '이미지ID';
COMMENT ON COLUMN posting_image.posting_id IS '공고ID';
COMMENT ON COLUMN posting_image.seq        IS '순서 (1, 2, 3…)';
COMMENT ON COLUMN posting_image.url        IS '이미지 주소 (원본 서버 — 웹은 이 주소로 띄운다)';
COMMENT ON COLUMN posting_image.kept       IS '남김 여부 (rule base 결과, 판정 전이면 비움)';

-- ============================================================ ② 추출 결과
-- 추출 실행을 지우면 그 아래(모집 단위·항목·요건·요건 기술)도 함께 지워진다.

CREATE TABLE extraction_run (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    posting_id       bigint        NOT NULL REFERENCES posting (id) ON DELETE CASCADE,
    model            text          NOT NULL,
    prompt_version   text          NOT NULL,
    dict_version     text          NOT NULL,
    input_hash       char(64)      NOT NULL,
    input_tokens     integer       NOT NULL CHECK (input_tokens >= 0),
    output_tokens    integer       NOT NULL CHECK (output_tokens >= 0),
    cost_usd         numeric(10,6) NOT NULL CHECK (cost_usd >= 0),
    retried          boolean       NOT NULL DEFAULT false,
    review_reasons   jsonb         NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(review_reasons) = 'array'),
    review_result    text          CONSTRAINT extraction_run_review_result_check CHECK (review_result IN ('정상', '제외', '다시')),
    review_feedback  text,
    reviewed_at      timestamptz,
    llm_output_raw   jsonb,
    is_current       boolean       NOT NULL DEFAULT false,
    run_at           timestamptz   NOT NULL DEFAULT now(),
    CHECK ((review_result IS NULL) = (reviewed_at IS NULL)),
    CONSTRAINT extraction_run_review_feedback_check
        CHECK (review_result IS DISTINCT FROM '다시'   -- 공백·탭·줄바꿈·전각/줄바꿈 없는 공백만 있으면 빈 피드백
               OR btrim(coalesce(review_feedback, ''), E' \t\r\n 　') <> '')
);
COMMENT ON TABLE  extraction_run                IS '추출 실행';
COMMENT ON COLUMN extraction_run.id             IS '실행ID';
COMMENT ON COLUMN extraction_run.posting_id     IS '공고ID';
COMMENT ON COLUMN extraction_run.model          IS '모델 (예: gpt-5.6-luna)';
COMMENT ON COLUMN extraction_run.prompt_version IS '프롬프트 버전';
COMMENT ON COLUMN extraction_run.dict_version   IS '사전 판 (사전 내용 지문, 2026-10-31 전 결과는 0.1.1 같은 번호)';
COMMENT ON COLUMN extraction_run.input_hash     IS '입력 해시 (같은 입력이면 다시 부르지 않음)';
COMMENT ON COLUMN extraction_run.input_tokens   IS '입력 토큰 (다시 부름 포함 합계)';
COMMENT ON COLUMN extraction_run.output_tokens  IS '출력 토큰 (다시 부름 포함 합계)';
COMMENT ON COLUMN extraction_run.cost_usd       IS '비용 (달러, 실행 당시 가격)';
COMMENT ON COLUMN extraction_run.retried        IS '다시 부름 (모집 단위 검사에 걸려 한 번 더 불렀나)';
COMMENT ON COLUMN extraction_run.review_reasons IS '확인 필요 사유 (예: [{"검사":1,"내용":"..."}], 비면 확인 불필요)';
COMMENT ON COLUMN extraction_run.review_result  IS '검토 결과 (정상: 결과 맞음 / 제외: 앞으로 자동 처리·웹에서 뺌 / 다시: 피드백을 붙여 다음 ① 때 다시 추출, 안 봤으면 비움)';
COMMENT ON COLUMN extraction_run.review_feedback IS '검토 피드백 (다시일 때 꼭, 다시 추출할 때 LLM 입력 끝에 붙인다)';
COMMENT ON COLUMN extraction_run.reviewed_at    IS '확인 시각';
COMMENT ON COLUMN extraction_run.llm_output_raw IS '표준화 전 답 (LLM 이 준 JSON 그대로, 2026-10-27 이전 결과는 비어 있음)';
COMMENT ON COLUMN extraction_run.is_current     IS '현재 사용 (공고마다 최대 하나)';
COMMENT ON COLUMN extraction_run.run_at         IS '실행 시각';

CREATE TABLE recruit_unit (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id      bigint   NOT NULL REFERENCES extraction_run (id) ON DELETE CASCADE,
    seq         smallint NOT NULL CHECK (seq >= 1),
    name        text     NOT NULL,
    is_it       boolean  NOT NULL,
    job         text     CHECK (job IN ('백엔드', '데이터 엔지니어', '그 외')),
    career      text     NOT NULL CHECK (career IN ('신입', '경력', '신입·경력', '언급없음')),
    years_text  text     NOT NULL DEFAULT '',
    min_years   smallint CHECK (min_years BETWEEN 0 AND 50),
    max_years   smallint CHECK (max_years BETWEEN 0 AND 50),
    UNIQUE (run_id, seq),
    CHECK (min_years IS NULL OR max_years IS NULL OR min_years <= max_years)
);
COMMENT ON TABLE  recruit_unit            IS '모집 단위 (공고 안에서 따로 뽑는 자리)';
COMMENT ON COLUMN recruit_unit.id         IS '단위ID';
COMMENT ON COLUMN recruit_unit.run_id     IS '실행ID';
COMMENT ON COLUMN recruit_unit.seq        IS '순서 (LLM 답의 순서)';
COMMENT ON COLUMN recruit_unit.name       IS '이름 (예: 서버 개발자 (경력))';
COMMENT ON COLUMN recruit_unit.is_it      IS 'IT 직무 (false 면 이름·경력만, 항목 없음)';
COMMENT ON COLUMN recruit_unit.job        IS '직무 (백엔드/데이터 엔지니어/그 외 — 그 외는 이름·경력만, 항목 없음. 업무 내용으로 판단. 2026-11-12 전에 추출한 자리는 fill_unit_job.py 로 채움, 비면 아직 모름)';
COMMENT ON COLUMN recruit_unit.career     IS '경력 구분 (신입/경력/신입·경력/언급없음)';
COMMENT ON COLUMN recruit_unit.years_text IS '연수 (공고에 적힌 글 그대로, 예: 3년 이상)';
COMMENT ON COLUMN recruit_unit.min_years  IS '최소 연수 (매칭용 숫자, 없으면 비움)';
COMMENT ON COLUMN recruit_unit.max_years  IS '최대 연수 (매칭용 숫자, 없으면 비움)';

CREATE TABLE unit_item (
    id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    unit_id   bigint   NOT NULL REFERENCES recruit_unit (id) ON DELETE CASCADE,
    category  text     NOT NULL CHECK (category IN ('필수', '우대', '업무', '기타')),
    seq       smallint NOT NULL CHECK (seq >= 1),
    text      text     NOT NULL,
    quote     text     NOT NULL,
    UNIQUE (unit_id, category, seq)
);
COMMENT ON TABLE  unit_item          IS '항목 (자리에 적힌 한 줄)';
COMMENT ON COLUMN unit_item.id       IS '항목ID';
COMMENT ON COLUMN unit_item.unit_id  IS '단위ID';
COMMENT ON COLUMN unit_item.category IS '칸 (필수/우대/업무/기타)';
COMMENT ON COLUMN unit_item.seq      IS '순서 (칸 안에서)';
COMMENT ON COLUMN unit_item.text     IS '개조식 한 줄';
COMMENT ON COLUMN unit_item.quote    IS '근거 (공고 원문 그대로)';

CREATE TABLE requirement (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    item_id        bigint NOT NULL REFERENCES unit_item (id) ON DELETE CASCADE,
    capability_id  bigint NOT NULL REFERENCES capability (id) ON DELETE RESTRICT,
    other_name     text   NOT NULL DEFAULT '',
    relation       text   NOT NULL CHECK (relation IN ('예시', '택1', '모두', '능력만'))
);
COMMENT ON TABLE  requirement               IS '요건 (한 줄이 요구하는 능력 하나)';
COMMENT ON COLUMN requirement.id            IS '요건ID';
COMMENT ON COLUMN requirement.item_id       IS '항목ID';
COMMENT ON COLUMN requirement.capability_id IS '능력ID (맞는 능력이 없으면 ''기타'')';
COMMENT ON COLUMN requirement.other_name    IS '기타 이름 (능력이 ''기타''일 때만)';
COMMENT ON COLUMN requirement.relation      IS '관계 (예시/택1/모두/능력만)';

CREATE TABLE requirement_tech (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    requirement_id  bigint NOT NULL REFERENCES requirement (id) ON DELETE CASCADE,
    tech_id         bigint REFERENCES tech (id) ON DELETE RESTRICT,
    written_name    text   NOT NULL
);
COMMENT ON TABLE  requirement_tech                IS '요건 기술';
COMMENT ON COLUMN requirement_tech.id             IS '요건기술ID';
COMMENT ON COLUMN requirement_tech.requirement_id IS '요건ID';
COMMENT ON COLUMN requirement_tech.tech_id        IS '기술ID (사전에 없으면 비움)';
COMMENT ON COLUMN requirement_tech.written_name   IS '적힌 이름 (공고 표기 그대로, 예: 스프링 부트)';

-- ============================================================ ⑤ 회사에 맞춘 평가
-- 2026-12-01 회사 사업 × 공고 직무로 '이 회사에서 더 볼 쪽'을 공고마다 최대 3개(company_focus.py 가 채움, 지원자 쪽이 GitHub 로 확인).

CREATE TABLE company_profile (
    company_id      bigint      PRIMARY KEY REFERENCES company (id) ON DELETE CASCADE,
    found           boolean     NOT NULL,
    summary         text        NOT NULL DEFAULT '',
    sources         text[]      NOT NULL DEFAULT '{}',
    model           text        NOT NULL,
    prompt_version  text        NOT NULL,
    searched_at     timestamptz NOT NULL DEFAULT now(),
    CHECK (found = (summary <> ''))
);
COMMENT ON TABLE  company_profile                IS '회사 정보 (웹 검색으로 찾은 회사 사업 요약, 회사마다 하나)';
COMMENT ON COLUMN company_profile.company_id     IS '회사ID';
COMMENT ON COLUMN company_profile.found          IS '찾음 여부 (이 회사가 맞다고 확신할 수 없거나 정보가 없으면 거짓)';
COMMENT ON COLUMN company_profile.summary        IS '사업 요약 (무엇을 만들거나 파는지·주요 고객·규모, 2~3문장, 못 찾으면 빈 글)';
COMMENT ON COLUMN company_profile.sources        IS '출처 주소 목록 (근거로 쓴 웹 주소 1~3개)';
COMMENT ON COLUMN company_profile.model          IS '모델';
COMMENT ON COLUMN company_profile.prompt_version IS '지시문 판 (지시문 지문 12자리)';
COMMENT ON COLUMN company_profile.searched_at    IS '검색 시각';

CREATE TABLE posting_focus (
    posting_id      bigint      NOT NULL REFERENCES posting (id) ON DELETE CASCADE,
    seq             smallint    NOT NULL CHECK (seq BETWEEN 1 AND 3),
    run_id          bigint      NOT NULL REFERENCES extraction_run (id) ON DELETE CASCADE,
    focus           text        NOT NULL CHECK (focus <> ''),
    criterion       text        NOT NULL CHECK (criterion <> ''),
    reason          text        NOT NULL,
    company_quote   text        NOT NULL,
    posting_quote   text        NOT NULL,
    model           text        NOT NULL,
    prompt_version  text        NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (posting_id, seq)
);
COMMENT ON TABLE  posting_focus                IS '더 볼 쪽 (회사 사업 × 공고 직무로 지원자 GitHub 에서 특히 더 확인할 것, 공고마다 최대 3개)';
COMMENT ON COLUMN posting_focus.posting_id     IS '공고ID';
COMMENT ON COLUMN posting_focus.seq            IS '순서 (중요한 순, 1~3)';
COMMENT ON COLUMN posting_focus.run_id         IS '실행ID (만들 때 본 추출 실행 — 현재 사용이 아니면 공고가 다시 추출된 뒤의 옛 결과)';
COMMENT ON COLUMN posting_focus.focus          IS '더 볼 쪽 (15자 안팎, 예: 쿠폰 중복 발급 막기)';
COMMENT ON COLUMN posting_focus.criterion      IS '기준 한 줄 (GitHub 코드를 보고 예/아니오로 판단, ''~하는 코드를 짜 봤나'')';
COMMENT ON COLUMN posting_focus.reason         IS '이유 (회사가 ~해서 → 이 직무는 ~)';
COMMENT ON COLUMN posting_focus.company_quote  IS '회사 근거 (회사 정보 요약에 그대로 있는 구절)';
COMMENT ON COLUMN posting_focus.posting_quote  IS '공고 근거 (공고 업무·필수·우대 줄에 그대로 있는 구절)';
COMMENT ON COLUMN posting_focus.model          IS '모델';
COMMENT ON COLUMN posting_focus.prompt_version IS '지시문 판 (지시문 지문 12자리)';
COMMENT ON COLUMN posting_focus.created_at     IS '만든 시각';

-- ============================================================ 색인
-- PostgreSQL 은 FK 칸에 색인을 자동으로 만들지 않는다. 자주 잇거나 거르는 칸에 만든다.

CREATE INDEX ON posting (company_id);
CREATE INDEX ON posting (status, last_checked_at);              -- 3일마다 수정 확인할 공고 고르기
CREATE INDEX ON posting_image (posting_id);
CREATE INDEX ON extraction_run (posting_id);
CREATE UNIQUE INDEX extraction_run_one_current
    ON extraction_run (posting_id) WHERE is_current;           -- 공고마다 '현재 사용'은 최대 하나
CREATE INDEX extraction_run_review_queue
    ON extraction_run (run_at)
    WHERE review_reasons <> '[]'::jsonb AND review_result IS NULL;  -- 사람이 확인할 목록
CREATE INDEX ON recruit_unit (run_id);
CREATE INDEX ON unit_item (unit_id);
CREATE INDEX ON requirement (item_id);
CREATE INDEX ON requirement (capability_id);                   -- 능력별 통계·매칭
CREATE INDEX ON requirement_tech (requirement_id);
CREATE INDEX ON requirement_tech (tech_id);                    -- 기술별 통계·매칭
CREATE INDEX ON tech_capability (capability_id);
CREATE UNIQUE INDEX tech_capability_one_primary
    ON tech_capability (tech_id) WHERE is_primary;             -- 기술마다 대표 능력은 최대 하나
CREATE INDEX ON dictionary_change (changed_at);
CREATE INDEX ON capability (parent_id);
CREATE INDEX ON tech (parent_id);
CREATE INDEX ON capability USING gin (aliases);                -- 별칭으로 찾기
CREATE INDEX ON tech USING gin (aliases);
CREATE INDEX posting_focus_run_id_idx ON posting_focus (run_id);

-- 팀원(웹 관리자 페이지)은 파이프라인 표를 읽기만 하되, 추출 실행의 검토 칸 세 개만 쓸 수 있다(2026-11-24 사용자 결정).
-- team 역할이 없는 DB(노트북·CI)에서는 건너뛴다.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'team') THEN
        GRANT UPDATE (review_result, review_feedback, reviewed_at) ON extraction_run TO team;
    END IF;
END $$;

COMMIT;

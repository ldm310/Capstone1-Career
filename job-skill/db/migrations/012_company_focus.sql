-- 2026-12-01 회사에 맞춘 평가(사용자 결정): 회사 사업 × 공고 직무로 '이 회사에서 더 볼 쪽'을 공고마다 최대 3개 적는다.
-- 지원자 역량 쪽(lv-stat)이 '기준 한 줄'을 보고 GitHub 코드에서 직접 확인한다(기술 목록을 넘기지 않음).
-- 회사 정보는 웹 검색(채용 사이트 기업정보는 쓰지 않음), 항목은 회사 소개 구절 + 공고 구절이 실제로 있어야 남김(company_focus.py).
-- 여러 번 돌려도 안전.
BEGIN;
SET LOCAL search_path TO public;

CREATE TABLE IF NOT EXISTS company_profile (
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

CREATE TABLE IF NOT EXISTS posting_focus (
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

CREATE INDEX IF NOT EXISTS posting_focus_run_id_idx ON posting_focus (run_id);
COMMIT;

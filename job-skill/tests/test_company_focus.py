"""회사에 맞춘 평가(더 볼 쪽) — 근거 구절 검사와 RDS 넣기(2026-12-01 사용자 결정)."""
from __future__ import annotations

import json

import psycopg
import pytest

import company_focus as cf
from test_db_queries import add_posting, add_run

BIZ = "오픈마켓 이커머스. 판매자 약 60만, 할인 행사·쿠폰."
LINES = {"업무": ["가격/혜택 계산 API 개발"], "필수": ["대량 동시 요청 환경에서 쿠폰 발급 정합성 보장"], "우대": []}


def _item(focus, cq, pq):
    return {"focus": focus, "criterion": f"{focus} 코드를 짜 봤나", "reason": "", "company_quote": cq, "posting_quote": pq}


def test_check_keeps_only_quoted_items():
    """회사 구절·공고 구절이 실제로 있어야 남긴다. 지어낸 구절·공고에 없는 구절·같은 회사 근거는 버린다."""
    kept, dropped = cf.check(BIZ, LINES, [_item("쿠폰", "할인 행사·쿠폰", "쿠폰 발급 정합성"),
                                          _item("지어냄", "실시간 경매", "가격/혜택 계산"),
                                          _item("공고없음", "판매자 약 60만", "추천 시스템"),
                                          _item("겹침", "할인 행사", "혜택 계산 API")])
    assert [k["focus"] for k in kept] == ["쿠폰"]
    assert [(d["focus"], d["why"]) for d in dropped] == [("지어냄", "회사 소개에 없는 구절"), ("공고없음", "공고에 없는 구절"),
                                                         ("겹침", "앞 항목과 같은 회사 근거")]


def test_check_ignores_spacing_and_dots():
    kept, _ = cf.check(BIZ, LINES, [_item("쿠폰", "할인 행사 쿠폰", "쿠폰발급 정합성")])
    assert len(kept) == 1


def test_no_company_info_keeps_nothing():
    kept, dropped = cf.check("", LINES, [_item("쿠폰", "할인 행사·쿠폰", "쿠폰 발급 정합성")])
    assert kept == [] and dropped[0]["why"] == "회사 소개에 없는 구절"


def test_keeps_at_most_three():
    biz = "가나다라마 바사아자차 카타파하가 나다라마바 사아자차카"
    items = [_item(str(i), q, "가격/혜택 계산") for i, q in enumerate(["가나다라마", "바사아자차", "카타파하가", "나다라마바", "사아자차카"])]
    kept, _ = cf.check(biz, LINES, items)
    assert len(kept) == 3


def test_prompt_version_is_stable():
    assert cf.prompt_version(cf.F_INSTR, cf.F_SCHEMA) == cf.prompt_version(cf.F_INSTR, cf.F_SCHEMA)
    assert cf.prompt_version(cf.F_INSTR, cf.F_SCHEMA) != cf.prompt_version(cf.C_INSTR, cf.C_SCHEMA)


def _write(path, rows):
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def test_load_writes_tables(db, tmp_path):
    """회사 정보는 회사마다 하나(덮어씀), 더 볼 쪽은 공고마다 다시 넣고 현재 추출 실행을 적는다. 다시 넣어도 같다."""
    a, b = add_posting(db, "A"), add_posting(db, "B")
    run_a = add_run(db, a)
    cid = db.execute("SELECT company_id FROM posting WHERE id = %s", (a,)).fetchone()[0]
    comp, focus = tmp_path / "c.jsonl", tmp_path / "f.jsonl"
    _write(comp, [{"key": str(cid), "name": "(주)지어낸회사", "found": True, "summary": BIZ, "sources": ["https://example.com"]}])
    kept = [_item("쿠폰 중복 막기", "할인 행사·쿠폰", "쿠폰 발급 정합성"), _item("가격 계산", "판매자 약 60만", "가격/혜택 계산")]
    _write(focus, [{"key": str(a), "kept": kept, "dropped": []}, {"key": str(b), "kept": kept, "dropped": []}])
    stat = cf.load(db, str(comp), str(focus))
    assert stat == {"회사": 1, "공고": 1, "더 볼 쪽": 2, "건너뜀(현재 실행 없음)": 1}   # B 는 추출 실행이 없음
    rows = db.execute("SELECT posting_id, seq, run_id, focus FROM posting_focus ORDER BY seq").fetchall()
    assert rows == [(a, 1, run_a, "쿠폰 중복 막기"), (a, 2, run_a, "가격 계산")]
    assert db.execute("SELECT found, summary FROM company_profile").fetchall() == [(True, BIZ)]
    cf.load(db, str(comp), str(focus))
    assert db.execute("SELECT count(*) FROM posting_focus").fetchone()[0] == 2


def test_profile_found_must_match_summary(db):
    cid = db.execute("INSERT INTO company (name) VALUES ('(주)빈회사') RETURNING id").fetchone()[0]
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute("INSERT INTO company_profile (company_id, found, summary, model, prompt_version) VALUES (%s, true, '', 'm', 'v')", (cid,))

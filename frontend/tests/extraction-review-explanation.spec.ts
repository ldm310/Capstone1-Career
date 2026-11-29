import { expect, test } from "@playwright/test";
import { explainReviewReason } from "../lib/extraction-review-explanation";

test("머리말 수와 이름 종류 수를 각각 보존하고 차이를 누락 수로 단정하지 않는다", () => {
  const original = "모집 직무 칸 12개 / 만든 자리 이름 3개";
  const result = explainReviewReason({ 검사: 2, 내용: original });
  expect(result.original).toBe(original);
  expect(result.facts).toEqual([
    ["입력에서 감지한 모집부문 머리말", "12개"],
    ["추출한 직무 이름 종류", "3개"],
  ]);
  expect(result.check).toContain("반복");
  expect(JSON.stringify(result)).not.toMatch(/9개|누락된 직무 수/);
});

test("사이트 조건과 추출 경력을 구분하고 빈 결과를 지어내지 않는다", () => {
  for (const career of ["경력, 신입", ""]) {
    const original = `경력 조건 '신입 · 경력' / 만든 자리 경력: ${career}`;
    const result = explainReviewReason({ 내용: original });
    expect(result.original).toBe(original);
    expect(result.facts).toEqual([
      ["사이트 경력 조건", "신입 · 경력"],
      ["추출된 경력", career || "기록 없음"],
    ]);
  }
});

test("구판 IT와 현재 직무별 경고에서 해당 자리와 비어 있는 세 항목을 보존한다", () => {
  for (const target of ["IT", "백엔드", "데이터 엔지니어"]) {
    const original = `${target} 자리 '합성 자리'의 필수·우대·업무가 비어 있음`;
    const result = explainReviewReason({ 검사: 3, 내용: original });
    expect(result.original).toBe(original);
    expect(result.target).toEqual({ name: "합성 자리", job: target });
    expect(result.facts).toEqual([
      ["확인할 자리", "합성 자리"],
      ["검사 대상", target],
      ["비어 있는 항목", "자격요건 · 우대사항 · 담당업무"],
    ]);
  }
});

test("다른 형식·숫자·미지 사유의 기록은 그대로 남고 비교값을 추측하지 않는다", () => {
  for (const [reason, original] of [
    [
      { 검사: 2, 내용: "모집 직무 칸 ?개 / 만든 자리 이름 1개" },
      "모집 직무 칸 ?개 / 만든 자리 이름 1개",
    ],
    [{ 검사: 77 }, '{"검사":77}'],
    [{ 내용: 0 }, "0"],
    [3, "3"],
    [{ message: "<합성> 기록" }, "<합성> 기록"],
    ["예전 형식", "예전 형식"],
    [null, "null"],
  ] as const) {
    const result = explainReviewReason(reason);
    expect(result.original).toBe(original);
    expect(result.facts).toEqual([["저장된 검토 사유", original]]);
    expect(result.target).toBeUndefined();
  }
});

for (const [condition, extracted] of [
  ["신입만", "경력"],
  ["경력 2년 이상", "신입"],
]) {
  test(`단일 경력 조건 ‘${condition}’에 맞는 확인 사항을 안내한다`, () => {
    const { check } = explainReviewReason({
      내용: `경력 조건 '${condition}' / 만든 자리 경력: ${extracted}`,
    });
    expect(check).toContain(condition);
    expect(check).not.toContain("신입과 경력");
  });
}

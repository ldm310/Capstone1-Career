import { expect, test, type Page, type Route } from "@playwright/test";
import type {
  ExtractionReviewDetail,
  ReviewItem,
} from "../types/extraction-review";
import {
  buildExtractionHarness,
  openExtractionPage,
} from "./helpers/extraction-review-harness";

let harness: Awaited<ReturnType<typeof buildExtractionHarness>>;
test.beforeAll(async () => {
  harness = await buildExtractionHarness();
});

const first: ReviewItem = {
  id: "71",
  revision: "synthetic-revision",
  status: "OPEN",
  feedback: "",
  company: "합성 표본",
  title: "합성 검토 A",
  postingNo: "1",
  site: "합성",
  sourceUrl: "",
  updatedAt: "2025-01-01T00:00:00Z",
  reviewReasons: [
    { 검사: 2, 내용: "모집 직무 칸 12개 / 만든 자리 이름 3개" },
    {
      검사: 3,
      내용: "데이터 엔지니어 자리 '합성 두 번째 자리'의 필수·우대·업무가 비어 있음",
    },
  ],
};
const second: ReviewItem = {
  ...first,
  id: "72",
  title: "합성 검토 B",
  status: "SKIPPED",
  reviewReasons: [
    { 검사: 1, 내용: "경력 조건 '신입 · 경력' / 만든 자리 경력: 경력" },
  ],
};
const quote = "합성 일치 문구 A&B";
const fallback = "합성 추출 요약";
const long = "합성긴문구".repeat(200);
function detail(review: ReviewItem): ExtractionReviewDetail {
  return {
    review,
    posting: {
      id: "99",
      lastCheckedAt: review.updatedAt,
      bodyHtml:
        '<h2>합성 본문</h2><p>합성 일치 문구 A&amp;B</p><p hidden>합성 추출 요약</p><script>합성 추출 요약</script><p title="합성 추출 요약">' +
        long +
        "</p>",
      images: [],
    },
    extraction: {
      id: review.id,
      isCurrent: true,
      model: "fixture",
      promptVersion: "test",
      dictVersion: "test",
      runAt: review.updatedAt,
      rawOutput: { positions: [] },
      units: [
        {
          id: "100",
          name: "합성 첫 자리",
          job: "백엔드",
          career: "신입",
          years: "",
          isIt: true,
          items: [{ category: "필수", text: "합성 요약 A", quote }],
        },
        {
          id: "101",
          name: "합성 두 번째 자리",
          job: "데이터 엔지니어",
          career: "경력",
          years: "2년",
          isIt: true,
          items: [{ category: "기타", text: fallback, quote: fallback }],
        },
        {
          id: "102",
          name: long,
          job: null,
          career: "언급없음",
          years: "",
          isIt: false,
          items: [],
        },
      ],
    },
  };
}
type DetailReply = (
  route: Route,
  item: ReviewItem,
  count: number,
) => Promise<void>;
async function screen(page: Page, reply?: DetailReply, item = first) {
  const reads: string[] = [];
  const writes: unknown[] = [];
  await page.route("**/api/admin/extraction-reviews**", async (r) => {
    const url = new URL(r.request().url());
    if (r.request().method() !== "GET") {
      writes.push(r.request().postDataJSON());
      return r.fulfill({ json: { saved: true } });
    }
    if (url.pathname.endsWith("/extraction-reviews")) {
      const result =
        url.searchParams.get("status") === "SKIPPED" ? second : item;
      return r.fulfill({
        json: {
          total: 1,
          items: [result],
          counts: {},
          nextOffset: null,
          lastPipelineAt: null,
        },
      });
    }
    const id = url.pathname.split("/").pop()!;
    reads.push(id);
    const record = id === second.id ? second : item;
    return reply
      ? reply(r, record, reads.length)
      : r.fulfill({ json: detail(record) });
  });
  await openExtractionPage(page, harness);
  return { reads, writes };
}
const evidence = (page: Page) =>
  page.getByRole("region", { name: "저장된 추출 근거" });
const buttons = (page: Page) =>
  page.getByRole("button", { name: "근거와 추출 결과 확인" });
const compare = (page: Page) =>
  page.getByRole("button", { name: "원문과 LLM 결과 비교" });

test("목록에서 비교값과 판정 안내를 읽고 여러 사유의 실제 근거를 한 번만 조회한다", async ({
  page,
}) => {
  const { reads, writes } = await screen(page);
  const row = page.locator("article.review-row");
  for (const value of [
    "모집부문 머리말",
    "12개",
    "직무 이름 종류",
    "3개",
    "반복",
    "현재 결과를 정상으로 기록",
    "다음 수집",
    "변경·마감 확인 대상",
  ]) {
    await expect(row).toContainText(value);
  }
  expect(reads).toEqual([]);
  await buttons(page).first().click();
  const panel = evidence(page);
  for (const value of [
    "합성 첫 자리",
    "저장 분류",
    "백엔드",
    "경력",
    "신입",
    "분류 기록 없음",
    "당시",
    "위치",
  ]) {
    await expect(panel).toContainText(value);
  }
  await expect(panel.getByRole("blockquote")).toHaveText(quote);
  await buttons(page).last().click();
  await expect(panel).toContainText("합성 두 번째 자리");
  await expect(panel).not.toContainText("합성 첫 자리");
  await expect(panel.getByRole("blockquote")).toHaveCount(0);
  await expect(panel).toContainText("추출 문구 · " + fallback);
  await expect(panel).toContainText("일치하는 인용을 확인할 수 없습니다");
  await panel.getByRole("button", { name: "전체 원문·이미지 비교" }).click();
  await expect(
    page.locator('iframe[title="저장된 공고 원문"]'),
  ).toHaveAttribute("sandbox", "");
  await expect(
    page.getByRole("region", { name: "상세 검토 사유" }),
  ).toContainText("12개");
  expect(reads).toEqual(["71", "71"]);
  expect(writes).toEqual([]);
});

test("다른 실행의 응답과 조회 오류는 재시도할 수 있고 판정은 저장하지 않는다", async ({
  page,
}) => {
  const { reads, writes } = await screen(page, async (r, item, count) => {
    if (count === 1)
      return r.fulfill({ status: 503, json: { error: "합성 조회 실패" } });
    const value = detail(item);
    if (count === 2) value.extraction.id = second.id;
    if (count === 3) value.review = second;
    return r.fulfill({ json: value });
  });
  await buttons(page).first().click();
  await expect(page.getByRole("alert")).toContainText("합성 조회 실패");
  for (let i = 0; i < 2; i++) {
    await page.getByRole("button", { name: "근거 다시 불러오기" }).click();
    await expect(page.getByRole("alert")).toContainText("실행 번호");
    await expect(evidence(page)).toHaveCount(0);
  }
  await page.getByRole("button", { name: "근거 다시 불러오기" }).click();
  await expect(evidence(page)).toContainText("합성 첫 자리");
  expect(reads).toHaveLength(4);
  expect(writes).toEqual([]);
});

test("근거 조회를 닫거나 목록을 바꾼 뒤의 늦은 응답은 표시하지 않는다", async ({
  page,
}) => {
  let release!: () => void;
  const delayed = new Promise<void>((resolve) => {
    release = resolve;
  });
  let finishedLate = 0;
  const { reads, writes } = await screen(page, async (r, item) => {
    if (item.id === first.id) await delayed;
    const value = detail(item);
    if (item.id === second.id) {
      value.extraction.units = [];
      value.posting.bodyHtml = null;
    }
    await r.fulfill({ json: value });
    if (item.id === first.id) finishedLate++;
  });
  await buttons(page).first().click();
  await expect(
    page.getByRole("status").filter({ hasText: "근거를 불러오는 중" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "근거 닫기" }).click();
  await expect(
    page.getByRole("status").filter({ hasText: "근거를 불러오는 중" }),
  ).toHaveCount(0);
  await buttons(page).first().click();
  await expect.poll(() => reads.length).toBe(2);
  await page.getByLabel("처리 상태").selectOption("SKIPPED");
  await buttons(page).first().click();
  await expect(evidence(page)).toContainText("저장된 직무가 없습니다");
  release();
  await expect.poll(() => finishedLate).toBe(2);
  await expect(page.getByRole("heading", { name: second.title })).toBeVisible();
  await expect(evidence(page)).not.toContainText("합성 첫 자리");
  expect(writes).toEqual([]);
});

test("구판·이미지 전용 자료의 한계를 알리고 현재 실행과 마감 잠금을 보존한다", async ({
  page,
}) => {
  const { writes } = await screen(
    page,
    async (r, item) => {
      const value = detail(item);
      value.extraction.isCurrent = false;
      value.posting.bodyHtml = null;
      value.posting.images = [
        { seq: 1, url: "https://example.invalid/fixture.png", kept: true },
      ];
      return r.fulfill({ json: value });
    },
    { ...first, deadlinePassed: true },
  );
  await expect(page.getByRole("button", { name: "정상 등록" })).toBeDisabled();
  await expect(
    page.getByRole("button", { name: "재추출 피드백" }),
  ).toBeDisabled();
  await compare(page).click();
  await buttons(page).first().click();
  await expect(evidence(page)).toContainText("이전 실행");
  await expect(evidence(page)).toContainText("이미지만 저장");
  await expect(evidence(page).getByRole("blockquote")).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "검토 대기로 되돌리기" }),
  ).toBeDisabled();
  expect(writes).toEqual([]);
});

for (const width of [1440, 390, 320]) {
  test(`긴 저장 근거의 줄바꿈과 기존 판정 요청 (${width}px)`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    const { writes } = await screen(page);
    await buttons(page).first().click();
    await expect(evidence(page)).toContainText(long);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
    expect(writes).toEqual([]);
    if (width === 1440) {
      const comparisonWidth = (await page
        .locator(".review-failure")
        .boundingBox())!.width;
      const postingWidth = (await page
        .locator(".review-posting")
        .boundingBox())!.width;
      expect(comparisonWidth).toBeGreaterThanOrEqual(postingWidth);
      await page.getByRole("button", { name: "정상 등록" }).click();
      await expect
        .poll(() => writes)
        .toEqual([
          {
            id: "71",
            revision: "synthetic-revision",
            action: "APPROVE",
            feedback: "",
          },
        ]);
      return;
    }
    await compare(page).click();
    await buttons(page).first().click();
    await expect(evidence(page)).toContainText(long);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
    await page.getByRole("button", { name: "재추출 피드백" }).click();
    await page
      .getByRole("textbox", { name: "재추출 피드백" })
      .fill("합성 본문 대조를 요청합니다.");
    await page
      .getByRole("button", { name: "피드백 저장 및 재추출 요청" })
      .click();
    await expect
      .poll(() => writes)
      .toEqual([
        {
          id: "71",
          revision: "synthetic-revision",
          action: "RETRY",
          feedback: "합성 본문 대조를 요청합니다.",
        },
      ]);
  });
}

test("검사 3은 동명 직무의 분류를 대조하고 구판·복수 단위의 한계를 표시한다", async ({
  page,
}) => {
  const name = "합성 공통 자리";
  const reason = (target: string) => ({
    내용: `${target} 자리 '${name}'의 필수·우대·업무가 비어 있음`,
  });
  const item = {
    ...first,
    reviewReasons: [reason("데이터 엔지니어"), reason("백엔드"), reason("IT")],
  };
  await screen(
    page,
    async (route, review) => {
      const value = detail(review);
      const base = { ...value.extraction.units[0], name, items: [] };
      value.extraction.units = [
        {
          ...base,
          id: "11",
          job: "데이터 엔지니어",
          career: "경력",
          years: "5년",
        },
        {
          ...base,
          id: "12",
          job: "백엔드",
          career: "신입",
          items: [{ category: "필수", text: "합성 전용 항목", quote: "" }],
        },
        {
          ...base,
          id: "13",
          job: "백엔드",
          career: "경력",
          years: "2년",
        },
        { ...base, id: "14", job: "그 외", isIt: false },
      ];
      return route.fulfill({ json: value });
    },
    item,
  );
  const rowReasons = page
    .locator("li")
    .filter({ has: page.getByRole("button", { name: /근거/ }) });
  await rowReasons.nth(0).getByRole("button").click();
  const panel = evidence(page);
  await expect(panel.locator(".review-evidence-unit")).toHaveCount(1);
  await expect(panel).toContainText("데이터 엔지니어");
  await expect(panel).not.toContainText("백엔드");
  await expect(panel).not.toContainText("합성 전용 항목");
  await rowReasons.nth(1).getByRole("button").first().click();
  await expect(panel.locator(".review-evidence-unit")).toHaveCount(2);
  await expect(panel).toContainText("어느 직무에서 경고가 발생했는지");
  await expect(panel).not.toContainText("데이터 엔지니어");
  await expect(panel).toContainText("합성 전용 항목");
  await rowReasons.nth(2).getByRole("button").first().click();
  await expect(panel.locator(".review-evidence-unit")).toHaveCount(3);
  await expect(panel).toContainText("구판");
  await expect(panel).toContainText("세부 분류");
  await expect(panel).not.toContainText("그 외");
});

const invalidImages = [
  "",
  "/fixture.png",
  "http://example.invalid/fixture.png",
];
for (const [source, html, imageUrls, expected] of [
  [
    "HTML에만 이미지",
    '<p><img src="https://example.invalid/fixture.png" alt="합성 이미지"></p>',
    [],
    "이미지만 저장",
  ],
  ["빈 본문", null, [], "대조할 본문 글자나 표시 가능한 이미지가 없습니다"],
  [
    "표시할 수 없는 본문 이미지 주소",
    invalidImages.map((url) => `<img src="${url}">`).join(""),
    [],
    "대조할 본문 글자나 표시 가능한 이미지가 없습니다",
  ],
  [
    "표시할 수 없는 별도 이미지 주소",
    null,
    invalidImages,
    "대조할 본문 글자나 표시 가능한 이미지가 없습니다",
  ],
  [
    "별도 이미지의 HTTPS 주소",
    null,
    [...invalidImages, "https://example.invalid/fixture.png"],
    "이미지만 저장",
  ],
  [
    "스타일 문구와 이미지",
    '<p style="font-weight:bold">합성 본문</p><img src="https://example.invalid/fixture.png">',
    [],
    "",
  ],
] as const) {
  test(`항목이 없는 실행의 자료 상태를 원문으로 판별한다 · ${source}`, async ({
    page,
  }) => {
    await screen(page, async (route, review) => {
      const value = detail(review);
      value.posting.bodyHtml = html;
      value.posting.images = imageUrls.map((url, seq) => ({
        url,
        seq,
        kept: true,
      }));
      value.extraction.units = [];
      return route.fulfill({ json: value });
    });
    await buttons(page).first().click();
    const panel = evidence(page);
    await expect(panel).toContainText("저장된 직무가 없습니다");
    if (expected) await expect(panel).toContainText(expected);
    else await expect(panel).not.toContainText("이미지만 저장");
    await expect(
      panel.getByRole("button", { name: "전체 원문·이미지 비교" }),
    ).toBeVisible();
  });
}

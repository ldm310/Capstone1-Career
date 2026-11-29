import { expect, test } from "@playwright/test";
import {
  buildExtractionHarness,
  openExtractionPage,
  type ExtractionHarness,
} from "./helpers/extraction-review-harness";

let harness: ExtractionHarness;
test.beforeAll(async () => {
  harness = await buildExtractionHarness();
});

for (const width of [1440, 390, 320]) {
  test(`${width}px에서 회원 근거 바로가기, 추출 검토 제목, 첫 요약 카드를 구분한다`, async ({
    page,
  }, testInfo) => {
    await page.setViewportSize({ width, height: 900 });
    await page.route("**/api/admin/extraction-reviews?*", (route) =>
      route.fulfill({
        json: {
          total: 0,
          items: [],
          counts: {},
          nextOffset: null,
          lastPipelineAt: null,
        },
      }),
    );
    await openExtractionPage(page, harness);
    const link = page.getByRole("link", { name: "회원별 미확인 근거" });
    const heading = page.getByRole("heading", {
      level: 2,
      name: "추출 검토",
      exact: true,
    });
    const firstCard = page.locator(".review-summary > div").first();
    await expect(firstCard).toContainText("0");
    await page.evaluate(() => document.fonts.ready);
    const [linkBox, headingBox, cardBox] = await Promise.all([
      link.boundingBox(),
      heading.boundingBox(),
      firstCard.boundingBox(),
    ]);
    const { size, lineHeight } = await heading.evaluate((el) => {
      const style = getComputedStyle(el);
      return {
        size: parseFloat(style.fontSize),
        lineHeight: parseFloat(style.lineHeight),
      };
    });
    expect
      .soft(
        headingBox!.y - (linkBox!.y + linkBox!.height),
        "바로가기와 제목 간격",
      )
      .toBeGreaterThanOrEqual(16);
    expect.soft(size, "제목 글자 크기").toBeGreaterThanOrEqual(20);
    expect.soft(lineHeight, "제목 행간").toBeGreaterThanOrEqual(size * 1.3);
    expect
      .soft(cardBox!.y, "제목 아래 첫 카드")
      .toBeGreaterThan(headingBox!.y + headingBox!.height);
    expect
      .soft(
        await page.evaluate(() => document.documentElement.scrollWidth),
        "가로 넘침",
      )
      .toBeLessThanOrEqual(width);
    if (width !== 320)
      await page.screenshot({
        path: testInfo.outputPath("extraction-layout.png"),
      });
  });
}

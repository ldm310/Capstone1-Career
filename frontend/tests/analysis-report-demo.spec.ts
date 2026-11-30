import { expect, test } from "@playwright/test";

test("analysis completion contains seven-category report with project findings", async ({
  page,
}) => {
  await page.goto("/analysis?demo=radar");
  await expect(
    page.getByRole("heading", { name: "분석 완료", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("list", { name: "기본 역량별 LV" }).getByRole("listitem"),
  ).toHaveCount(7);
  const radar = page.getByRole("img", { name: "기본 역량 7각형" });
  await expect(radar.locator("[data-analysis-axis]")).toHaveCount(7);
  await expect(radar.locator("[data-analysis-result=complete]")).toBeVisible();
  await expect(page).toHaveURL(/\/analysis\?demo=radar$/);
  const tabs = page.getByRole("tablist", { name: "역량 카테고리" });
  await expect(tabs.getByRole("tab")).toHaveCount(7);
  await expect(tabs.getByRole("tab", { name: "백엔드 개발" })).toContainText(
    "LV 4.2",
  );
  await expect(
    page.getByText("분석한 저장소 20개", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText("근거 출처 3개", { exact: true })).toBeVisible();
  const sources = page.getByRole("list", { name: "반영된 근거 출처" });
  await expect(sources.getByRole("listitem")).toHaveCount(3);
  await sources.getByText("결제 연동 서비스", { exact: true }).click();
  await expect(sources.getByText("payments.ts", { exact: true })).toBeVisible();
  await sources.getByText("배송 상태 관리", { exact: true }).click();
  await expect(
    sources.getByText("shipments.test.ts", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText("src/api", { exact: true })).toBeVisible();
  await expect(page.getByText("orders.ts", { exact: true })).toBeVisible();
  await expect(
    page.getByText("정상·실패 응답을 검증하는 통합 테스트 확인", {
      exact: true,
    }),
  ).toBeVisible();
  await page.getByRole("button", { name: /인증과 접근 권한/ }).click();
  await expect(sources.getByRole("listitem")).toHaveCount(1);
  await expect(page.getByText("roles.test.ts", { exact: true })).toBeVisible();
  await expect(page.getByText("orders.ts", { exact: true })).toHaveCount(0);
  await tabs.getByRole("tab", { name: "AI 기술" }).click();
  await expect(
    page.getByText("프로젝트 포트폴리오.pdf", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText("4쪽", { exact: true })).toBeVisible();
  await expect(
    page.getByRole("link", { name: "채용공고에서 더 자세한 내 역량 확인하기" }),
  ).toHaveAttribute("href", "/jobs");
});

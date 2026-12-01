import { expect, test } from "@playwright/test";

test("analysis completion contains seven-category report with project findings", async ({
  page,
}) => {
  const pageErrors: string[] = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  await page.goto("/analysis?demo=radar");
  await expect(
    page.getByRole("heading", { name: "분석 결과", exact: true }),
  ).toBeVisible();
  await expect(page.getByText("분석 자료 2개", { exact: true })).toBeVisible();
  await expect(
    page.getByRole("list", { name: "기본 역량별 LV" }).getByRole("listitem"),
  ).toHaveCount(7);
  const radar = page.getByRole("img", { name: "기본 역량 7각형" });
  await expect(radar.locator("[data-analysis-axis]")).toHaveCount(7);
  await expect(radar.locator("[data-analysis-result=complete]")).toBeVisible();
  await expect(page).toHaveURL(/\/analysis\?demo=radar$/);
  const projects = page.getByRole("region", {
    name: "프로젝트별 분석",
    exact: true,
  });
  await expect(
    projects.getByRole("heading", { name: "역량 근거", exact: true }).first(),
  ).toBeVisible();
  await expect(
    projects.getByText("portfolio/reservation-api", { exact: true }),
  ).toBeVisible();
  await expect(
    projects.getByText(/소규모 매장의 온라인 예약을 관리/),
  ).toBeVisible();
  await expect(projects.getByText("담당 작업", { exact: true })).toBeVisible();
  await expect(
    projects.getByText(/동일 요청이 재전송되면 기존 예약을 반환/),
  ).toBeVisible();
  await expect(
    projects.getByText("src/api/reservations.ts", { exact: true }),
  ).toBeVisible();
  await expect(
    projects.getByText("백엔드 API 개발과 통합 테스트", { exact: true }),
  ).toBeVisible();
  await expect(projects.getByText("2.7 / 3점", { exact: true })).toBeVisible();
  await projects.getByText("예약 문의 분류 실습", { exact: true }).click();
  await expect(projects.getByText("4쪽", { exact: false })).toBeVisible();
  await expect(
    projects.getByText("분류 모델 검증과 오분류 분석", { exact: true }),
  ).toBeVisible();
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
  await sources.getByText("portfolio/payment-gateway", { exact: true }).click();
  await expect(sources.getByText("payments.ts", { exact: true })).toBeVisible();
  await sources
    .getByText("portfolio/shipment-tracker", { exact: true })
    .click();
  await expect(
    sources.getByText("shipments.test.ts", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText("src/api", { exact: true })).toBeVisible();
  await expect(
    page.getByText("reservations.ts", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("정상·실패 응답을 검증하는 통합 테스트 확인", {
      exact: true,
    }),
  ).toBeVisible();
  await page.getByRole("button", { name: /인증과 접근 권한/ }).click();
  await expect(sources.getByRole("listitem")).toHaveCount(1);
  await expect(page.getByText("roles.test.ts", { exact: true })).toBeVisible();
  await expect(page.getByText("reservations.ts", { exact: true })).toHaveCount(
    0,
  );
  await tabs.getByRole("tab", { name: "AI 기술" }).click();
  await expect(
    page.getByText("프로젝트 포트폴리오.pdf", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText("4쪽", { exact: true })).toBeVisible();
  await expect(
    page.getByRole("link", { name: "채용공고에서 더 자세한 내 역량 확인하기" }),
  ).toHaveAttribute("href", "/jobs");
  expect(pageErrors).toEqual([]);
});

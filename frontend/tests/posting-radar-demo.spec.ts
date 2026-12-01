import { expect, test } from "@playwright/test";

test("공고 적합도 테스트에서 예시 점수와 항목별 근거를 확인한다", async ({
  page,
}) => {
  const hydrationErrors: string[] = [];
  page.on("pageerror", (error) => {
    if (error.message.includes("Hydration failed")) {
      hydrationErrors.push(error.message);
    }
  });
  await page.goto("/jobs/test");
  await expect(
    page.getByRole("heading", { name: "공고 적합도 테스트" }),
  ).toBeVisible();
  const report = page.getByRole("region", { name: "공고 역량", exact: true });
  await expect(
    report
      .getByRole("status", { name: "공고 적합도" })
      .locator(".posting-score-number"),
  ).toHaveText("74/ 100점");
  await expect(report.locator("[data-radar-shape]")).toHaveCount(2);
  await expect(
    report.getByText("18.5 ÷ 25 × 100 = 74점", { exact: true }),
  ).toBeVisible();
  await expect(
    report.getByText("src/api/orders.ts", { exact: true }),
  ).toBeVisible();
  await report.locator("summary").filter({ hasText: "캐시 최적화" }).click();
  await expect(
    report.getByText("src/cache/availability.ts", { exact: true }),
  ).toBeVisible();
  await expect(
    report.getByText("이력서.pdf, 2쪽", { exact: true }),
  ).toBeVisible();
  expect(hydrationErrors).toEqual([]);
});

test("two postings in the same role have different custom radar axes", async ({
  page,
}) => {
  await page.goto("/jobs?demo=radar");
  const list = page.getByRole("region", { name: "예시 채용 공고" });
  await list.getByRole("link", { name: "서비스 백엔드 개발자" }).click();
  await expect(
    page.getByRole("heading", { name: "서비스 백엔드 개발자" }),
  ).toBeVisible();
  await expect(
    page.getByText("REST API 설계 및 외부 서비스 연동 경험", { exact: true }),
  ).toBeVisible();
  await page.getByRole("tab", { name: "역량 분석" }).click();

  const panel = page.getByRole("tabpanel", { name: "역량 분석" });
  const chart = panel.getByRole("group", { name: "기본 역량 LV" });
  await expect(chart.locator("[data-radar-axis]")).toHaveCount(7);
  await expect(
    chart.locator("[data-radar-reference='successful']"),
  ).toBeVisible();
  await expect(
    panel.getByText("합격자 평균 (총 5명)", { exact: true }),
  ).toBeVisible();
  await expect(chart.locator("[data-highlighted=true]")).toHaveAttribute(
    "data-radar-axis",
    "B",
  );
  const svg = await chart.elementHandle();
  await chart
    .getByRole("button", { name: "백엔드 개발: 내 LV 4.2, 세부 분석 보기" })
    .click();
  await expect(chart).toHaveCount(0);
  const custom = panel.getByRole("group", { name: "공고 전용 카테고리 LV" });
  await expect(custom.locator("[data-radar-axis]")).toHaveCount(5);
  await expect(
    custom.locator("[data-radar-reference='successful']"),
  ).toBeVisible();
  await expect(
    panel.getByText("합격자 평균 (총 5명)", { exact: true }),
  ).toBeVisible();
  await expect(
    panel.getByText("경쟁자 평균 (총 16명)", { exact: true }),
  ).toHaveCount(0);
  await expect(
    panel
      .locator(".posting-radar-skills")
      .getByRole("button", { name: /^API 설계/ }),
  ).toContainText("합격자 평균 4.2");
  expect(
    await custom.evaluate((node, original) => node === original, svg),
  ).toBe(true);
  await expect(
    panel.getByRole("status", { name: "공고 적합도" }).locator(".sr-only"),
  ).toHaveText("74 / 100점");
  await expect(panel.locator(".posting-score-progress")).toHaveAttribute(
    "stroke-dashoffset",
    "26",
  );
  await expect(custom.getByText("API 설계", { exact: true })).toBeVisible();
  await expect(
    custom.getByRole("button", { name: "API 설계: 내 LV 4.5" }),
  ).toBeVisible();
  await expect(
    panel.getByRole("heading", { name: "API 설계 근거" }),
  ).toBeVisible();
  await expect(
    panel.getByText("src/api/orders.ts", { exact: true }),
  ).toBeVisible();
  await expect(
    panel.getByText("이력서.pdf, 1쪽", { exact: true }),
  ).toBeVisible();
  await custom.getByRole("button", { name: /^인증·권한: 내 LV/ }).click();
  await expect(
    panel.getByRole("heading", { name: "인증·권한 근거" }),
  ).toBeVisible();
  await expect(
    panel.getByText("src/auth/roles.ts", { exact: true }),
  ).toBeVisible();
  const project = panel.getByRole("article", {
    name: "예약 서비스 API 프로젝트에서 찾은 근거",
  });
  await expect(project).toHaveCount(1);
  const implementation = project
    .getByRole("listitem")
    .filter({ hasText: "권한 설계" });
  await expect(implementation).toContainText("src/auth/roles.ts");
  await expect(implementation).toContainText(
    "관리자와 일반 회원의 접근 범위를",
  );
  const verification = project
    .getByRole("listitem")
    .filter({ hasText: "예외 검증" });
  await expect(verification).toContainText("tests/auth/roles.test.ts");
  await expect(verification).toContainText(
    "권한 없는 요청이 403을 받는 경로 검증",
  );
  await expect(
    panel.getByText("src/api/orders.ts", { exact: true }),
  ).toHaveCount(0);

  await page.getByRole("link", { name: "공고 목록" }).click();
  await list.getByRole("link", { name: "정산 백엔드 개발자" }).click();
  await expect(
    page.getByText("정산 배치의 재처리와 중복 방지 경험", { exact: true }),
  ).toBeVisible();
  await page.getByRole("tab", { name: "역량 분석" }).click();
  await expect(chart.locator("[data-radar-axis]")).toHaveCount(7);
  await expect(
    chart.locator("[data-radar-reference='competitors']"),
  ).toBeVisible();
  await panel
    .locator(".posting-radar-overview")
    .getByRole("button", { name: /백엔드 개발.*세부 분석 보기/ })
    .press("Enter");
  await expect(custom.locator("[data-radar-axis]")).toHaveCount(4);
  await expect(
    custom.locator("[data-radar-reference='competitors']"),
  ).toBeVisible();
  await expect(
    panel.getByText("경쟁자 평균 (총 12명)", { exact: true }),
  ).toBeVisible();
  await expect(
    panel.getByText("이 공고에 합격자 자료가 없어 경쟁자 평균을 표시합니다.", {
      exact: true,
    }),
  ).toBeVisible();
  await expect(custom.getByText("정산 배치", { exact: true })).toBeVisible();
  await expect(custom.getByText("API 설계", { exact: true })).toHaveCount(0);
  await expect(
    panel.getByRole("status", { name: "공고 적합도" }).locator(".sr-only"),
  ).toHaveText("70 / 100점");
  await panel.getByRole("button", { name: "기본 역량", exact: true }).click();
  await expect(chart).toBeVisible();
});

import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
test("public capability experience shows the highlighted radar and three focus bars without private analysis", async ({
  page,
}) => {
  await page.route("**/api/account", (route) =>
    route.fulfill({ json: { user: null, guest: false } }),
  );
  const mutations: string[] = [],
    privateRequests: string[] = [];
  page.on("request", (request) => {
    if (request.method() !== "GET") mutations.push(request.url());
    if (
      /\/api\/(career|growth|jobs\/my-levels|jobs\/focus|lv-stat\/analysis|analysis-preview|analyze)(\?|$)/.test(
        request.url(),
      )
    )
      privateRequests.push(request.url());
  });
  await page.goto("/experience");
  await expect(page).toHaveURL(/\/experience$/);
  await expect(
    page.getByRole("heading", { name: "백엔드 서비스 개발자", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("tab", { name: "역량 분석", exact: true }),
  ).toHaveAttribute("aria-selected", "true");
  const chart = page.getByRole("img", { name: "기본 역량 7각형" });
  await expect(chart).toBeVisible();
  await expect(chart.locator("[data-analysis-axis]")).toHaveCount(7);
  await expect(chart.locator("[data-highlighted='true']")).toHaveCount(1);
  await expect(chart.locator("[data-highlighted='true'] polygon")).toHaveCount(
    0,
  );
  const pulse = chart.locator(".analysis-lv-pulse");
  await expect(pulse).toHaveCount(1);
  await expect(chart.locator(".analysis-lv-halo")).toHaveCount(1);
  await expect(pulse).toHaveCSS("animation-name", "none");
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await expect(pulse).toHaveCSS("animation-iteration-count", "infinite");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect(page.getByRole("meter")).toHaveCount(3);
  await page.getByRole("button", { name: "공고별 세부 역량 근거" }).click();
  const evidence = page.getByRole("region", { name: "공고별 세부 역량 근거" });
  await expect(evidence.getByRole("article")).toHaveCount(3);
  await expect(
    page
      .getByRole("region", { name: "공고별 세부 역량", exact: true })
      .locator(".posting-focus-evidence"),
  ).toHaveCount(0);
  const cards = evidence.locator(".posting-focus-evidence-grid");
  const desktopCards = await cards
    .getByRole("article")
    .evaluateAll((articles) =>
      articles.map((article) => article.getBoundingClientRect().toJSON()),
    );
  expect(new Set(desktopCards.map(({ top }) => top)).size).toBe(1);
  expect(new Set(desktopCards.map(({ left }) => left)).size).toBe(3);
  await expect(evidence.getByText("tests/api/requests.test.ts")).toBeVisible();
  const retryEvidence = evidence
    .getByRole("article")
    .filter({ hasText: "중복 요청 방지" });
  const retrySummary = retryEvidence.locator("summary");
  await expect(
    retryEvidence.getByText("PROJECT", { exact: true }),
  ).toBeVisible();
  await expect(
    retryEvidence.getByText("request-service", { exact: true }),
  ).toBeVisible();
  await expect(retryEvidence.getByText("근거", { exact: true })).toBeVisible();
  await retrySummary.click();
  await expect(
    retryEvidence.getByText("src/requests/idempotency.ts"),
  ).toBeHidden();
  await expect(evidence.getByText("tests/api/requests.test.ts")).toBeVisible();
  await retrySummary.press("Enter");
  await expect(
    retryEvidence.getByText("src/requests/idempotency.ts"),
  ).toBeVisible();
  await expect(
    page.locator(
      ".example-switcher, .personal-keyword-list, .qualification-summary, .skill-row, .job-posting-section",
    ),
  ).toHaveCount(0);
  await expect(chart.locator('[data-analysis-point="D"] title')).toHaveText(
    "데이터베이스 LV 4.7",
  );
  await page.getByRole("tab", { name: "공고 내용", exact: true }).click();
  await expect(page).toHaveURL(/\/experience\?view=posting$/);
  await expect(page.locator(".job-posting-section")).toHaveCount(3);
  await expect(chart).toHaveCount(0);
  await expect(page.locator(".job-posting")).toContainText(
    "Backend 개발 경력 3년 이상",
  );
  await page.getByRole("tab", { name: "역량 분석", exact: true }).click();
  await expect(page).toHaveURL(/\/experience\?view=stats$/);
  await expect(chart).toBeVisible();
  const evidenceButton = page.getByRole("button", {
    name: "공고별 세부 역량 근거",
  });
  await evidenceButton.click();
  await expect(evidenceButton).toHaveAttribute("aria-expanded", "true");
  await page.mouse.move(0, 0);
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: 950 });
    await expect(cards).toHaveCSS("grid-template-columns", /^\d+(\.\d+)?px$/);
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
  }
  expect(
    (
      await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
        .analyze()
    ).violations,
  ).toEqual([]);
  expect(mutations).toEqual([]);
  expect(privateRequests).toEqual([]);
  await page.screenshot({
    path: "work/current-posting-experience.png",
    fullPage: true,
  });
});
test("old onboarding URL opens the same posting experience", async ({
  page,
}) => {
  await page.goto("/onboarding");
  await expect(page).toHaveURL(/\/experience$/);
  await expect(
    page.getByRole("img", { name: "기본 역량 7각형" }),
  ).toBeVisible();
});

test("public posting uses its own focus criteria and keeps unscored bars pending", async ({
  page,
}) => {
  await page.route("**/api/jobs?id=**", (route) =>
    route.fulfill({
      json: {
        jobs: [
          {
            id: "be:42",
            company: "표본 회사",
            title: "백엔드 개발자",
            category: "backend",
            skillCategories: ["B", "D"],
            location: "서울",
            employment: "정규직",
            workplace: null,
            postedAt: null,
            url: "",
          },
        ],
      },
    }),
  );
  await page.route("**/api/account", (route) =>
    route.fulfill({ json: { user: null, guest: false } }),
  );
  await page.route("**/api/jobs/keywords?**", (route) =>
    route.fulfill({
      json: {
        keywords: [
          {
            id: "77",
            text: "SQL 쿼리 튜닝",
            categoryCodes: ["D"],
            level: null,
          },
        ],
      },
    }),
  );
  await page.route("**/api/jobs/focus?**", (route) => {
    expect(new URL(route.request().url()).searchParams.get("jobId")).toBe(
      "be:42",
    );
    return route.fulfill({
      json: {
        items: [
          {
            seq: 1,
            focus: "조회 성능 개선",
            criterion: "실행 계획을 비교했는지 확인",
            reason: "검색 요청의 응답 시간을 줄이는 업무입니다.",
            postingQuote: "검색 API 성능 최적화",
          },
        ],
      },
    });
  });
  await page.goto("/jobs?job=be%3A42&view=stats");
  await expect(page.locator('[data-analysis-axis="D"]')).toHaveAttribute(
    "data-highlighted",
    "true",
  );
  await expect(
    page
      .getByRole("region", { name: "공고별 세부 역량" })
      .getByRole("heading", { name: "조회 성능 개선" }),
  ).toBeVisible();
  const detail = page.getByRole("region", {
    name: "공고별 세부 역량",
    exact: true,
  });
  await expect(detail.getByText("평가 대기", { exact: true })).toBeVisible();
  await expect(detail.locator(".loading-spinner")).toHaveCount(0);
  await expect(page.getByRole("meter")).toHaveCount(0);
  await page.getByRole("button", { name: "공고별 세부 역량 근거" }).click();
  const evidence = page.getByRole("region", { name: "공고별 세부 역량 근거" });
  await expect(evidence.getByRole("article")).toHaveCount(1);
  await expect(evidence.getByText("검색 API 성능 최적화")).toBeVisible();
  await expect(
    evidence.getByText("개인 평가가 완료되면 표시됩니다."),
  ).toBeVisible();
});

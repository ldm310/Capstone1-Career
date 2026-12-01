import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mockPublicJobs } from "./public-jobs-fixture";
import { demoMemberEvidence } from "@/mock/analysis-report-demo";
import { analyzePdfProjects } from "@/lib/server/pdf-projects";

test("a PDF keeps the declared role and separate evidence for each project", () => {
  const document = "/documents/f1aa23";
  const report = analyzePdfProjects(
    [
      "프로젝트명: 예약 서비스",
      "개요: 예약 시간 관리",
      "담당 역할: API 개발",
      "REST API 요청 검증",
      "-- 1 of 2 --",
      "프로젝트: 정산 서비스",
      "REST API 오류 처리",
      "기술 스택",
      "Docker",
      "-- 2 of 2 --",
    ].join("\n"),
    "resume.pdf",
    document,
    "career",
  );
  const { projects = [], projectFindings = [] } = report;
  expect(projects).toMatchObject([
    { title: "예약 서비스", description: "예약 시간 관리", role: "API 개발" },
    { title: "정산 서비스" },
  ]);
  expect(projects[1].role).toBeUndefined();
  expect(
    projectFindings.map(({ skill, url, sourcePage }) => [
      skill,
      url,
      sourcePage,
    ]),
  ).toEqual([
    ["REST API", `${document}#L4`, 1],
    ["REST API", `${document}#L7`, 2],
    ["Docker", `${document}#L9`, 2],
  ]);
  expect(projects.map(({ findingIds }) => findingIds)).toEqual([
    [projectFindings[0].id],
    [projectFindings[1].id],
  ]);
  expect(report.findings.map(({ skill }) => skill)).toEqual(["REST API", "Docker"]);
});

const pdf = {
  name: "resume.pdf",
  mimeType: "application/pdf",
  buffer: Buffer.from("%PDF-1.4 fictional resume fixture"),
};
async function prepare(page: Page) {
  await page.route("**/api/account", (route) =>
    route.fulfill({
      json: { user: { id: "test-member", name: "테스트 회원" }, guest: false },
    }),
  );
  await page.route("**/api/career", (route) =>
    route.fulfill({ json: { workspace: { runs: [], documents: [] } } }),
  );
  await page.route("**/api/lv-stat/evidence", (route) =>
    route.fulfill({ json: { evidence: null } }),
  );
  await mockPublicJobs(page);
}
async function addGithub(page: Page, name: string) {
  await page
    .getByLabel("공개 GitHub 저장소 URL")
    .fill(`https://github.com/example/${name}`);
  await page.getByRole("button", { name: "링크 추가", exact: true }).click();
}

for (const example of [false, true]) {
  test(`GitHub alone completes without a PDF (${example ? "example button" : "manual link"})`, async ({
    page,
  }) => {
    await prepare(page);
    const sent: string[] = [];
    let pdfRequests = 0;
    await page.route("**/api/documents", async (route) => {
      pdfRequests++;
      await route.fulfill({
        status: 400,
        json: { error: "Unexpected PDF request" },
      });
    });
    await page.route(
      example ? "**/api/analysis-preview" : "**/api/analyze",
      async (route) => {
        sent.push(route.request().postDataJSON().url);
        await route.fulfill({ json: { workspace: { runs: [] } } });
      },
    );
    await page.goto("/analysis");
    if (example)
      await page
        .getByRole("button", { name: "예시 링크 사용", exact: true })
        .click();
    else await addGithub(page, "only-github");
    await expect(page.locator(".analysis-source-list li")).toHaveCount(1);
    await expect(page.getByLabel("공개 GitHub 저장소 URL")).toHaveValue("");
    const start = page.getByRole("button", {
      name: "분석 시작하기",
      exact: true,
    });
    await expect(start).toBeEnabled();
    await start.click();
    await expect(
      page.getByRole("heading", { name: "분석 결과", exact: true }),
    ).toBeVisible();
    expect(sent).toEqual([
      example
        ? "https://github.com/career-demo/order-service"
        : "https://github.com/example/only-github",
    ]);
    expect(pdfRequests).toBe(0);
  });
}

test("mixed sources are submitted once and unmeasured LV is preserved on completion", async ({
  page,
}) => {
  await prepare(page);
  const sent: string[] = [];
  await page.route("**/api/analyze", async (route) => {
    sent.push(route.request().postDataJSON().url);
    await route.fulfill({ json: { workspace: { runs: [] } } });
  });
  await page.route("**/api/documents", async (route) => {
    sent.push("pdf");
    await route.fulfill({ json: { workspace: { runs: [] } } });
  });
  await page.goto("/analysis");
  const start = page.getByRole("button", {
    name: "분석 시작하기",
    exact: true,
  });
  await expect(start).toBeDisabled();
  await addGithub(page, "one");
  await expect(start).toBeEnabled();
  await addGithub(page, "two");
  await page
    .getByLabel("PDF 이력서 추가")
    .setInputFiles([pdf, { ...pdf, name: "resume-2.pdf" }]);
  await expect(page.locator(".analysis-source-list li")).toHaveCount(4);
  await page.screenshot({ path: "work/analysis-sources.png", fullPage: true });
  await start.click();
  await expect(
    page.getByRole("heading", { name: "분석 결과", exact: true }),
  ).toBeVisible();
  expect(sent).toEqual([
    "https://github.com/example/one",
    "https://github.com/example/two",
    "pdf",
    "pdf",
  ]);
  const chart = page.getByRole("img", { name: "기본 역량 7각형" });
  await expect(chart.locator("[data-analysis-axis]")).toHaveCount(7);
  await expect(chart.locator("[data-analysis-result=complete]")).toHaveCount(0);
  await page.screenshot({ path: "work/analysis-complete.png", fullPage: true });
  await page
    .getByRole("link", { name: "채용공고에서 더 자세한 내 역량 확인하기" })
    .click();
  await expect(page).toHaveURL(/\/jobs$/);
  await expect(page.locator(".job-list-row")).toHaveCount(7);
});

test("the upload completion renders saved category LV and submitted source findings inline", async ({
  page,
}) => {
  await prepare(page);
  await page.route("**/api/lv-stat/evidence", (route) =>
    route.fulfill({ json: { evidence: demoMemberEvidence } }),
  );
  await page.route("**/api/analyze", (route) =>
    route.fulfill({
      json: {
        workspace: {
          runs: [
            {
              id: "latest-run",
              title: "example/only-github",
              at: "2026-12-01T00:00:00Z",
              projects: [
                {
                  title: "example/only-github",
                  description: "주문을 등록하고 상태를 확인하는 서비스",
                  source: "github",
                  findingIds: ["latest-finding"],
                },
              ],
              findings: [
                {
                  id: "latest-finding",
                  skill: "REST API",
                  title: "src/api/orders.ts",
                  quote: "주문 API를 검증한 코드",
                  url: "https://github.com/example/only-github/blob/main/src/api/orders.ts#L5",
                },
              ],
            },
          ],
        },
      },
    }),
  );
  await page.goto("/analysis");
  await addGithub(page, "only-github");
  await page
    .getByRole("button", { name: "분석 시작하기", exact: true })
    .click();
  const completion = page.getByRole("region", {
    name: "분석 결과",
    exact: true,
  });
  await expect(
    completion
      .getByRole("img", { name: "기본 역량 7각형" })
      .locator("[data-analysis-result=complete]"),
  ).toBeVisible();
  await completion.getByRole("tab", { name: "백엔드 개발" }).click();
  await expect(
    completion.getByText("근거 출처 3개", { exact: true }),
  ).toBeVisible();
  await expect(
    completion.getByText("example/only-github", { exact: false }),
  ).toBeVisible();
  await expect(
    completion.getByText("주문 API를 검증한 코드", { exact: true }),
  ).toBeVisible();
  await expect(
    completion.getByText("주문을 등록하고 상태를 확인하는 서비스"),
  ).toBeVisible();
  await expect(
    completion.getByText("역할을 확인할 수 있는 자료가 없어요."),
  ).toBeVisible();
  await expect(
    completion.getByText("점수 미산정", { exact: true }),
  ).toBeVisible();
  await expect(
    completion.getByRole("link", { name: "src/api/orders.ts", exact: true }),
  ).toHaveAttribute(
    "href",
    "https://github.com/example/only-github/blob/main/src/api/orders.ts#L5",
  );
  await expect(page).toHaveURL(/\/analysis$/);
});

test("a PDF alone is sufficient and unsupported, duplicate and oversized sources are rejected", async ({
  page,
}) => {
  await prepare(page);
  await page.route("**/api/documents", (route) =>
    route.fulfill({ json: { workspace: { runs: [] } } }),
  );
  await page.goto("/analysis");
  const files = page.getByLabel("PDF 이력서 추가");
  await files.setInputFiles({
    name: "resume.md",
    mimeType: "text/markdown",
    buffer: Buffer.from("text"),
  });
  await expect(page.locator(".analysis-error")).toContainText("PDF 파일만");
  await expect(page.locator(".analysis-source-list li")).toHaveCount(0);
  await files.setInputFiles({ ...pdf, buffer: Buffer.alloc(10_000_001) });
  await expect(page.locator(".analysis-error")).toContainText("10MB 이하");
  await files.setInputFiles(pdf);
  await expect(page.locator(".analysis-source-list li")).toHaveCount(1);
  await page
    .getByRole("button", { name: "분석 시작하기", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "분석 결과", exact: true }),
  ).toBeVisible();
});

test("partial failures retry only failed sources and never report full completion early", async ({
  page,
}) => {
  await prepare(page);
  const sent: string[] = [];
  let failing = true;
  await page.route("**/api/analyze", async (route) => {
    const url = route.request().postDataJSON().url as string;
    sent.push(url);
    await route.fulfill(
      failing && url.endsWith("two")
        ? { status: 502, json: { error: "저장소 연결 실패" } }
        : { json: { workspace: { runs: [] } } },
    );
  });
  await page.goto("/analysis");
  await addGithub(page, "one");
  await addGithub(page, "one");
  await expect(page.locator(".analysis-error")).toContainText("이미 추가");
  await addGithub(page, "two");
  await page
    .getByRole("button", { name: "분석 시작하기", exact: true })
    .click();
  await expect(page.locator(".analysis-error")).toContainText("일부 자료");
  await expect(
    page.getByRole("heading", { name: "분석 결과", exact: true }),
  ).toHaveCount(0);
  failing = false;
  await page.getByRole("button", { name: "실패한 자료 다시 분석하기" }).click();
  await expect(
    page.getByRole("heading", { name: "분석 결과", exact: true }),
  ).toBeVisible();
  expect(sent).toEqual([
    "https://github.com/example/one",
    "https://github.com/example/two",
    "https://github.com/example/two",
  ]);
});

test("public jobs and home need no session, old skills URLs redirect, and analysis works on mobile", async ({
  page,
}) => {
  await mockPublicJobs(page);
  let guestRequests = 0;
  await page.route("**/api/career", (route) =>
    route.fulfill({ status: 401, json: { error: "Unauthorized" } }),
  );
  await page.route("**/api/guest", (route) => {
    guestRequests++;
    return route.fulfill({ status: 500 });
  });
  await page.goto("/#market-preview");
  await expect(
    page.getByRole("navigation", { name: "주 메뉴" }).getByRole("link"),
  ).toHaveText(["홈", "채용 공고", "역량 비교", "공지사항"]);
  await expect(page.locator(".home-radar")).toHaveCount(0);
  await page.goto("/my-skills");
  await expect(page).toHaveURL(/\/jobs$/);
  await expect(page.locator(".job-list-row")).toHaveCount(7);
  await page.goto("/my-data");
  await expect(page).toHaveURL(/\/analysis$/);
  for (const width of [768, 390, 320]) {
    await page.setViewportSize({ width, height: 960 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
  }
  await page.screenshot({ path: "work/analysis-mobile.png", fullPage: true });
  expect(guestRequests).toBe(0);
  expect(
    (
      await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
        .analyze()
    ).violations,
  ).toEqual([]);
});

test("documents API rejects renamed text and Markdown even when called directly", async ({
  request,
}) => {
  const headers = { origin: "http://127.0.0.1:3000" };
  await request.post("/api/account", {
    headers,
    data: {
      action: "register",
      email: `pdf-test-${Date.now()}@example.com`,
      password: "Career-test-2026!",
      name: "PDF 테스트",
    },
  });
  for (const name of ["resume.pdf", "resume.md"]) {
    const response = await request.post("/api/documents", {
      headers,
      multipart: {
        file: {
          name,
          mimeType: "application/pdf",
          buffer: Buffer.from("Not a PDF, just text"),
        },
      },
    });
    expect(response.ok()).toBe(false);
    expect((await response.json()).error).toContain("PDF");
  }
});

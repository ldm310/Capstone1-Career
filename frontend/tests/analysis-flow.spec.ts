import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { demoBasicLvEvidence } from "@/mock/basic-lv-evidence";
import { v2Profile } from "./fixtures/lv-stat-v2";
import { mockPublicJobs } from "./public-jobs-fixture";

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
test("GitHub starts at registration and PDF starts on the separate progress screen", async ({
  page,
}) => {
  await prepare(page);
  const profile = v2Profile();
  const old = v2Profile(undefined, (p) => {
    p.jobId = "00000000-0000-4000-8000-000000000001";
    p.login = "previous-user";
  });
  const job = {
    id: profile.jobId,
    login: profile.login,
    input: `https://github.com/${profile.login}`,
  };
  let status = "idle";
  let accept!: () => void;
  const accepted = new Promise<void>((resolve) => {
    accept = resolve;
  });
  const posts: unknown[] = [];
  const deletions: unknown[] = [];
  await page.route("**/api/lv-stat/evidence", (route) =>
    route.fulfill({
      json: {
        evidence: {
          ...demoBasicLvEvidence,
          analyzedAt: profile.analyzedAt,
          categories: demoBasicLvEvidence.categories.map((category) =>
            category.code === "L"
              ? {
                  ...category,
                  items: [
                    {
                      id: "commits",
                      label: "커밋 수",
                      level: 3,
                      value: 51,
                      unit: "회",
                      included: true,
                      explanation: "분석에 반영된 커밋 수입니다.",
                      sourceNote: "",
                      details: [],
                      sources: [
                        {
                          name: "synthetic-user/sample-project",
                          value: 51,
                          unit: "회",
                          href: "https://github.com/synthetic-user/sample-project",
                        },
                      ],
                    },
                  ],
                }
              : category,
          ),
        },
      },
    }),
  );
  await page.route("**/api/lv-stat/analysis", async (route) => {
    if (route.request().method() === "POST") {
      posts.push(route.request().postDataJSON());
      await accepted;
      status = "running";
      return route.fulfill({
        status: 202,
        json: { job: { ...job, status: "queued" } },
      });
    }
    if (route.request().method() === "DELETE") {
      deletions.push(route.request().postDataJSON());
      return route.fulfill({ json: { job: null, profile: null } });
    }
    return route.fulfill({
      json: {
        job: status === "idle" ? null : { ...job, status, stage: "색인" },
        profile: status === "idle" ? null : status === "done" ? profile : old,
      },
    });
  });
  await page.goto("/analysis");
  await expect(page.locator('input[type="url"]')).toHaveCount(1);
  const input = page.getByLabel("GitHub 개인 계정 URL");
  const start = page.getByRole("button", { name: "GitHub 등록", exact: true });
  await expect(start).toBeVisible({ timeout: 5000 });
  await input.fill("https://github.com/synthetic-user/synthetic-repo");
  await start.click();
  await expect(
    page.locator(".github-lv-analysis").getByRole("alert"),
  ).toContainText("GitHub 계정 주소");
  expect(posts).toEqual([]);
  await input.fill("https://www.github.com/synthetic-user/?tab=repositories");
  await start.click();
  await expect(start).toBeDisabled();
  await expect.poll(() => posts).toEqual([{ url: job.input }]);
  try {
    await expect(page.getByText(old.login)).toHaveCount(0);
  } finally {
    accept();
  }
  const registered = page.getByRole("button", {
    name: "등록 완료",
    exact: true,
  });
  await expect(registered).toBeDisabled();
  await expect(page.getByText("등록 완료, 백그라운드 분석 중")).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "GitHub 링크 삭제" }),
  ).toHaveCount(0);
  await page.reload();
  await expect(page.getByText("색인", { exact: true })).toHaveCount(0);
  await expect(registered).toBeDisabled();
  await expect(
    page.getByRole("button", { name: "수정", exact: true }),
  ).toBeEnabled();
  await expect(
    page.getByRole("button", { name: "삭제", exact: true }),
  ).toBeEnabled();
  await expect(page.getByRole("link", { name: "역량 근거" })).toHaveCount(0);
  // 등록은 백그라운드에서 계속되고, 최종 제출에서만 PDF를 보낸다.
  let pdfs = 0;
  await page.route("**/api/documents", (route) => {
    pdfs++;
    return route.fulfill({ json: { workspace: {} } });
  });
  await page.getByLabel("PDF 이력서 추가").setInputFiles(pdf);
  expect(pdfs).toBe(0);
  await page.getByRole("button", { name: "분석 시작", exact: true }).click();
  await expect(page).toHaveURL(/\/analysis\?view=progress$/);
  await expect(
    page.getByRole("heading", { name: "분석 진행 중" }),
  ).toBeVisible();
  await expect(page.getByLabel("PDF 이력서 추가")).toHaveCount(0);
  await expect(page.getByLabel("GitHub 개인 계정 URL")).toHaveCount(0);
  await expect.poll(() => pdfs).toBe(1);
  await expect(page.getByRole("list", { name: "GitHub 분석 단계" })).toBeVisible();
  await expect(page.getByText("1개 중 1개 처리 완료")).toBeVisible();
  await expect(page.getByText("GitHub 분석 완료", { exact: true })).toHaveCount(
    0,
  );
  status = "done";
  await expect(
    page.getByRole("heading", { name: "분석 결과", exact: true }),
  ).toBeVisible({
    timeout: 12000,
  });
  await expect(
    page.getByRole("heading", { name: "PDF 분석 완료" }),
  ).toBeVisible();
  const card = page.locator(".github-lv-summary");
  await expect(card.getByText(profile.login, { exact: true })).toBeVisible({
    timeout: 12000,
  });
  await expect(card.locator("[data-analysis-axis]")).toHaveCount(7);
  const tabs = page.getByRole("tablist", { name: "역량 카테고리" });
  await expect(tabs.getByRole("tab")).toHaveCount(7);
  await expect(
    page.getByRole("link", { name: "synthetic-user/sample-project" }),
  ).toBeVisible();
  await expect(page.locator("[data-analysis-axis]")).toHaveCount(7);
  await expect(card.getByRole("link", { name: "역량 근거" })).toHaveCount(0);
  await expect(
    page.getByRole("link", { name: "채용 공고 바로가기" }),
  ).toHaveAttribute("href", "/jobs");
  expect(posts).toHaveLength(1);
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "GitHub 링크 삭제" }).click();
  await expect(card).toHaveCount(0);
  await expect(tabs).toHaveCount(0);
  await expect(
    page.getByRole("heading", { name: "PDF 분석 완료" }),
  ).toBeVisible();
  await expect(page).toHaveURL(/\/analysis\?view=progress$/);
  expect(deletions).toEqual([{ analysisId: job.id }]);
  expect(pdfs).toBe(1);
});

test("an unstarted GitHub registration can be edited and removed from its controls", async ({
  page,
}) => {
  await prepare(page);
  const original = {
    id: "00000000-0000-4000-8000-000000000001",
    login: "previous-user",
    status: "queued",
  };
  let job: typeof original | null = original;
  let deleted: unknown;
  await page.route("**/api/lv-stat/analysis", async (route) => {
    if (route.request().method() === "POST") {
      expect(route.request().postDataJSON()).toEqual({
        url: "https://github.com/corrected-user",
        replaceQueuedId: original.id,
      });
      job = { ...original, login: "corrected-user" };
      return route.fulfill({ status: 202, json: { job } });
    }
    if (route.request().method() === "DELETE") {
      deleted = route.request().postDataJSON();
      job = null;
    }
    return route.fulfill({ json: { job, profile: null } });
  });
  await page.goto("/analysis");
  const input = page.getByLabel("GitHub 개인 계정 URL");
  await expect(input).toHaveValue("https://github.com/previous-user");
  const form = page.locator(".github-lv-form");
  const actions = form.locator(".github-lv-registration-actions");
  const registered = form.getByRole("button", {
    name: "등록 완료",
    exact: true,
  });
  const edit = actions.getByRole("button", { name: "수정", exact: true });
  await expect(edit).toBeVisible();
  for (const width of [1440, 375]) {
    await page.setViewportSize({ width, height: 950 });
    const submitBox = (await registered.boundingBox())!;
    const actionsBox = (await actions.boundingBox())!;
    expect(actionsBox.y).toBeGreaterThanOrEqual(submitBox.y + submitBox.height);
    expect(actionsBox.x).toBeGreaterThanOrEqual(submitBox.x - 1);
    expect(actionsBox.x + actionsBox.width).toBeCloseTo(
      submitBox.x + submitBox.width,
      0,
    );
  }
  await edit.click();
  await expect(input).toBeFocused();
  const register = form.getByRole("button", { name: "등록하기", exact: true });
  await expect(register).toBeEnabled();
  await input.fill("https://github.com/corrected-user");
  await register.click();
  await expect(
    page.getByRole("button", { name: "등록 완료", exact: true }),
  ).toBeDisabled();
  await page.reload();
  await expect(input).toHaveValue("https://github.com/corrected-user");
  const registration = page.locator(".github-lv-analysis");
  await expect(registration).not.toContainText("등록 완료, 백그라운드 분석 중");
  await expect(registration.getByText("대기", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "분석 시작", exact: true }).click();
  await expect(page.getByRole("list", { name: "GitHub 분석 단계" })).toContainText("대기");
  await page.goBack();
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "삭제", exact: true }).click();
  await expect(input).toHaveValue("");
  expect(deleted).toEqual({ analysisId: original.id });
  await expect(
    page.getByRole("button", { name: "GitHub 등록", exact: true }),
  ).toBeDisabled();
});

test("a running GitHub registration can be changed or removed", async ({
  page,
}) => {
  await prepare(page);
  const original = {
    id: "00000000-0000-4000-8000-000000000003",
    login: "previous-user",
    status: "running",
    stage: "GitHub 호출 한도 대기",
  };
  const replacement = {
    ...original,
    login: "corrected-user",
    id: "00000000-0000-4000-8000-000000000004",
  };
  let job: typeof original | null = original;
  const mutations: unknown[] = [];
  await page.route("**/api/lv-stat/analysis", (route) => {
    const method = route.request().method();
    if (method === "DELETE") {
      mutations.push(route.request().postDataJSON());
      job = null;
    }
    if (method === "POST") {
      mutations.push(route.request().postDataJSON());
      job = replacement;
    }
    return route.fulfill({
      status: method === "POST" ? 202 : 200,
      json: { job, profile: null },
    });
  });
  await page.goto("/analysis");
  const input = page.getByLabel("GitHub 개인 계정 URL");
  const registered = page.getByRole("button", {
    name: "등록 완료",
    exact: true,
  });
  await expect(registered).toBeDisabled();
  const edit = page.getByRole("button", { name: "수정", exact: true });
  const change = page.getByRole("button", { name: "등록하기", exact: true });
  await edit.click();
  await expect(input).toBeFocused();
  await expect(change).toBeEnabled();
  await change.click();
  await expect(registered).toBeDisabled();
  expect(mutations).toEqual([]);

  await edit.click();
  await input.fill("https://github.com/corrected-user");
  page.once("dialog", (dialog) => dialog.dismiss());
  await change.click();
  expect(mutations).toEqual([]);
  page.once("dialog", (dialog) => dialog.accept());
  await change.click();
  await expect(registered).toBeDisabled();
  await expect(input).toHaveValue("https://github.com/corrected-user");
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "삭제", exact: true }).click();
  await expect(input).toHaveValue("");
  expect(mutations).toEqual([
    { analysisId: original.id },
    { url: "https://github.com/corrected-user" },
    { analysisId: replacement.id },
  ]);
});

test("pasting a control character never turns it into a different valid account URL", async ({
  page,
}) => {
  await prepare(page);
  await page.route("**/api/lv-stat/analysis", (route) =>
    route.fulfill({ json: { job: null, profile: null } }),
  );
  await page.goto("/analysis");
  const input = page.getByLabel("GitHub 개인 계정 URL");
  await input.fill("https://github.com/previous-user");
  await input.evaluate((field) => {
    const clipboardData = new DataTransfer();
    clipboardData.setData("text/plain", "https://github.com/syn\nthetic-user");
    field.dispatchEvent(
      new ClipboardEvent("paste", {
        clipboardData,
        bubbles: true,
        cancelable: true,
      }),
    );
  });
  await expect(
    page.locator(".github-lv-analysis").getByRole("alert"),
  ).toContainText("GitHub 계정 주소");
  await expect(input).toHaveValue("");
  await expect(
    page.getByRole("button", { name: "분석 시작", exact: true }),
  ).toBeDisabled();
});

test("a registered GitHub account can resume the progress screen without a PDF", async ({
  page,
}) => {
  await prepare(page);
  const profile = v2Profile();
  const job = {
    id: profile.jobId,
    login: profile.login,
    input: `https://github.com/${profile.login}`,
    status: "running",
    stage: "GitHub 호출 한도 대기",
  };
  let registered = false;
  let done = false;
  let pdfRequests = 0;
  await page.route("**/api/documents", (route) => {
    pdfRequests++;
    return route.fulfill({ status: 500 });
  });
  await page.route("**/api/lv-stat/analysis", (route) => {
    if (route.request().method() === "POST") {
      registered = true;
      return route.fulfill({ status: 202, json: { job } });
    }
    return route.fulfill({
      json: {
        job: !registered ? null : done ? { ...job, status: "done" } : job,
        profile: done ? profile : null,
      },
    });
  });
  await page.goto("/analysis");
  const begin = page.getByRole("button", { name: "분석 시작", exact: true });
  await expect(begin).toBeDisabled();
  await page.getByLabel("GitHub 개인 계정 URL").fill(job.input);
  await page.getByRole("button", { name: "GitHub 등록", exact: true }).click();
  await expect(begin).toBeEnabled();
  await expect(page).toHaveURL(/\/analysis$/);
  await begin.click();
  await expect(
    page.getByRole("heading", { name: "분석 진행 중", exact: true }),
  ).toBeVisible();
  await page.reload();
  const screen = page.getByRole("region", { name: "분석 진행 중" });
  await expect(screen.getByRole("status")).toContainText("호출 한도 대기");
  const steps = screen.getByRole("list", { name: "GitHub 분석 단계" });
  await expect(steps.getByRole("listitem")).toHaveCount(6);
  await expect(screen.getByRole("progressbar", { name: "호출 한도 대기" })).toBeVisible();
  await expect(
    screen.getByRole("button", { name: "GitHub 다시 분석" }),
  ).toHaveCount(0);
  done = true;
  await expect(
    page.getByRole("heading", { name: "분석 결과", exact: true }),
  ).toBeVisible({
    timeout: 12000,
  });
  await expect(
    page.locator(".github-lv-summary [data-analysis-axis]"),
  ).toHaveCount(7);
  expect(pdfRequests).toBe(0);
});

test("terminal GitHub failure shows its own screen and retry keeps the completed PDF", async ({
  page,
}) => {
  await prepare(page);
  const profile = v2Profile();
  const address = `https://github.com/${profile.login}`;
  const firstId = "00000000-0000-4000-8000-000000000009";
  const error = "GitHub에서 공개 프로젝트 목록을 끝까지 확인하지 못했습니다.";
  let outcome = "running";
  const submissions: unknown[] = [];
  let pdfUploads = 0;
  const job = () => ({
    id: submissions.length > 1 ? profile.jobId : firstId,
    login: profile.login,
    input: address,
    status: outcome,
    stage: "레포 찾기",
    error: outcome === "failed" ? error : undefined,
  });
  await page.route("**/api/documents", (route) => {
    pdfUploads++;
    return route.fulfill({ json: { workspace: {} } });
  });
  await page.route("**/api/lv-stat/analysis", (route) => {
    if (route.request().method() === "POST") {
      submissions.push(route.request().postDataJSON());
      outcome = "running";
      return route.fulfill({ status: 202, json: { job: job() } });
    }
    return route.fulfill({
      json: {
        job: submissions.length ? job() : null,
        profile: outcome === "done" ? profile : null,
      },
    });
  });
  await page.goto("/analysis");
  await page.getByLabel("GitHub 개인 계정 URL").fill(address);
  await page.getByRole("button", { name: "GitHub 등록", exact: true }).click();
  await page.getByLabel("PDF 이력서 추가").setInputFiles(pdf);
  await page.getByRole("button", { name: "분석 시작", exact: true }).click();
  await expect.poll(() => pdfUploads).toBe(1);
  outcome = "failed";
  const failure = page.getByRole("region", { name: "GitHub 분석 실패" });
  await expect(failure).toBeVisible({ timeout: 12000 });
  await expect(failure.getByText(error, { exact: true })).toBeVisible();
  await expect(
    failure.getByRole("heading", { name: "PDF 분석 완료" }),
  ).toBeVisible();
  await expect(
    failure.getByRole("link", { name: "채용 공고 바로가기" }),
  ).toHaveAttribute("href", "/jobs");
  await expect(
    failure.getByRole("button", { name: "자료 입력으로" }),
  ).toBeVisible();
  await expect(failure.locator(".analysis-spinner")).toHaveCount(0);
  await expect(
    failure.getByText("호출 한도가 풀리면", { exact: false }),
  ).toHaveCount(0);
  await failure.getByRole("button", { name: "GitHub 다시 분석" }).click();
  await expect(
    page.getByRole("heading", { name: "분석 진행 중" }),
  ).toBeVisible();
  await expect
    .poll(() => submissions)
    .toEqual([{ url: address }, { url: address }]);
  outcome = "done";
  await expect(
    page.getByRole("heading", { name: "분석 결과", exact: true }),
  ).toBeVisible({
    timeout: 12000,
  });
  await expect(
    page.locator(".github-lv-summary [data-analysis-axis]"),
  ).toHaveCount(7);
  expect(pdfUploads).toBe(1);
});

test("PDF files can be registered independently and unsupported or oversized files are rejected", async ({
  page,
}) => {
  await prepare(page);
  await page.route("**/api/lv-stat/analysis", (route) =>
    route.fulfill({ json: { job: null, profile: null } }),
  );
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
  await page.getByRole("button", { name: "분석 시작", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "PDF 분석 완료", exact: true }),
  ).toBeVisible();
  await expect(
    page
      .getByRole("region", { name: "분석 결과" })
      .getByRole("link", { name: "채용 공고 바로가기" }),
  ).toHaveAttribute("href", "/jobs");
});

test("PDF registration retries only failed files", async ({ page }) => {
  await prepare(page);
  const requests: string[] = [];
  let failing = true;
  await page.route("**/api/documents", (route) => {
    const second =
      route.request().postDataBuffer()?.includes(Buffer.from("resume-2.pdf")) ??
      false;
    requests.push(second ? "second" : "first");
    return route.fulfill(
      failing && second
        ? { status: 502, json: { error: "문서 등록 실패" } }
        : { json: { workspace: {} } },
    );
  });
  await page.goto("/analysis");
  const input = page.getByLabel("PDF 이력서 추가");
  await expect(input).toBeEnabled();
  await input.setInputFiles([pdf, { ...pdf, name: "resume-2.pdf" }]);
  await page.getByRole("button", { name: "분석 시작" }).click();
  await expect(page.getByText("문서 등록 실패", { exact: true })).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "PDF 분석 완료" }),
  ).toHaveCount(0);
  failing = false;
  await page.getByRole("button", { name: "실패한 PDF 다시 분석" }).click();
  await expect(
    page.getByRole("heading", { name: "PDF 분석 완료" }),
  ).toBeVisible();
  expect(requests).toEqual(["first", "second", "second"]);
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

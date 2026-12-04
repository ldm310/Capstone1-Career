import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { v2Profile } from "./fixtures/lv-stat-v2";

const labels = [
  "레포 찾기",
  "코드 받기",
  "기여 코드 확인",
  "역량 규칙 적용",
  "기본 LV 계산",
  "기술별 LV 계산",
];
const quota = "GitHub 호출 한도 대기";
const path = "/analysis?view=progress";
const profile = v2Profile();
const job = (stage?: string, progress?: unknown, status = "running") => ({
  id: profile.jobId,
  login: profile.login,
  status,
  stage,
  progress,
});
const list = (page: Page) =>
  page.getByRole("list", { name: "GitHub 분석 단계" });
const bar = (page: Page, name: string) =>
  page.getByRole("progressbar", { name, exact: true });

test.beforeEach(async ({ page }) => {
  await page.route("**/api/account", (route) =>
    route.fulfill({ json: { user: { id: "synthetic-member" }, guest: false } }),
  );
  await page.route("**/api/career", (route) =>
    route.fulfill({ json: { workspace: { runs: [], documents: [] } } }),
  );
  await page.route("**/api/lv-stat/evidence", (route) =>
    route.fulfill({ json: { evidence: null } }),
  );
});

async function mockReading(page: Page, reading: () => unknown) {
  await page.route("**/api/lv-stat/analysis", (route) =>
    route.fulfill({ json: reading() }),
  );
}

async function expectSteps(page: Page, current: number, state = "진행 중") {
  const items = list(page).getByRole("listitem");
  await expect(items).toHaveCount(labels.length);
  for (const [index, label] of labels.entries()) {
    const row = items.nth(index);
    const status =
      index < current ? "완료" : index === current ? state : "대기";
    await expect(row.getByText(label, { exact: true })).toBeVisible();
    await expect(row.getByText(status, { exact: true })).toBeVisible();
    await expect(
      row.getByRole("progressbar", { name: label, exact: true }),
    ).toHaveCount(1);
    if (index < current)
      await expect(bar(page, label)).toHaveAttribute("aria-valuenow", "100");
  }
}

test("only earlier stages are complete, even when the current counter reaches its total", async ({
  page,
}) => {
  let current = job("레포 찾기", null);
  await mockReading(page, () => ({ job: current, profile: null }));
  await page.clock.install();
  await page.goto(path);
  await expectSteps(page, 0);
  await expect(bar(page, labels[0])).not.toHaveAttribute("aria-valuenow");
  current = job("색인", { done: 3, total: 5 });
  await page.clock.fastForward(5000);
  await expectSteps(page, 2);
  await expect(bar(page, labels[2])).toHaveAttribute("aria-valuenow", "60");
  current = job("기술별 계산", { done: 5, total: 5 });
  await page.clock.fastForward(5000);
  await expectSteps(page, 5);
  await expect(bar(page, labels[5])).toHaveAttribute("aria-valuenow", "100");
});

test("first quota response, reload and resuming indexing use the worker's current counters", async ({
  page,
}) => {
  let current = job(quota, null);
  await mockReading(page, () => ({ job: current, profile: null }));
  await page.clock.install();
  await page.goto(path);
  await expectSteps(page, 0, "대기 중");
  const rows = list(page).getByRole("listitem");
  await expect(rows.nth(0).getByText("호출 한도 대기")).toBeVisible();
  await expect(bar(page, labels[0])).not.toHaveAttribute("aria-valuenow");
  for (const done of [0, 3]) {
    current = job(quota, { done, total: 5 });
    await page.reload();
    await expectSteps(page, 2, "대기 중");
    await expect(rows.nth(2).getByText("호출 한도 대기")).toBeVisible();
    await expect(bar(page, labels[2])).toHaveAttribute(
      "aria-valuenow",
      String(done * 20),
    );
    await expect(bar(page, "호출 한도 대기")).not.toHaveAttribute(
      "aria-valuenow",
    );
  }
  current = job("색인", { done: 4, total: 5 });
  await page.clock.fastForward(5000);
  await expectSteps(page, 2);
  await expect(bar(page, labels[2])).toHaveAttribute("aria-valuenow", "80");
  await expect(page.getByText("호출 한도 대기", { exact: true })).toHaveCount(
    0,
  );
});

test("invalid quota data is neutral, and a queued or unknown stage never inherits progress", async ({
  page,
}) => {
  let current = job(quota);
  await mockReading(page, () => ({ job: current, profile: null }));
  for (const snapshot of [
    job(quota),
    job("분석 재개 대기", { done: 4, total: 5 }, "queued"),
  ]) {
    current = snapshot;
    await page.goto(path);
    await expectSteps(page, -1);
    await expect(list(page).locator("[aria-valuenow]")).toHaveCount(0);
    await expect(list(page).getByText("호출 한도 대기")).toHaveCount(0);
    await expect(bar(page, "호출 한도 대기")).toHaveCount(
      current.stage === quota && current.status === "running" ? 1 : 0,
    );
  }
});

test("unusable counters on an active stage remain indeterminate", async ({
  page,
}) => {
  let progress: unknown;
  await mockReading(page, () => ({
    job: job("색인", progress),
    profile: null,
  }));
  for (progress of [null, { done: 6, total: 5 }]) {
    await page.goto(path);
    await expectSteps(page, 2);
    const gauge = bar(page, labels[2]);
    await expect(gauge).not.toHaveAttribute("aria-valuenow");
    await expect(gauge.locator("[style*=width]")).toHaveCount(0);
  }
});

test("legacy phase two and result confirmation keep the final step active", async ({
  page,
}) => {
  let matching = true;
  await mockReading(page, () => ({
    job: job("끝", { done: 5, total: 5 }, "done"),
    profile: matching ? { ...profile, phase2: "running" } : null,
  }));
  await page.goto(path);
  await expectSteps(page, 5);
  await expect(bar(page, labels[5])).not.toHaveAttribute("aria-valuenow");
  matching = false;
  await page.reload();
  await expectSteps(page, 5, "확인 중");
  await expect(bar(page, labels[5])).not.toHaveAttribute("aria-valuenow");
});

test("submitting and then awaiting receipt never displays the previous job's completion", async ({
  page,
}) => {
  let finishPost!: () => void;
  const pending = new Promise<void>((resolve) => {
    finishPost = resolve;
  });
  const old = job("끝", { done: 5, total: 5 }, "done");
  let postSent = false;
  let readsAfterPost = 0;
  await page.route("**/api/lv-stat/analysis", async (route) => {
    if (route.request().method() === "POST") {
      postSent = true;
      await pending;
      return route.fulfill({ status: 202, json: {} });
    }
    if (postSent) readsAfterPost++;
    return route.fulfill({ json: { job: old, profile } });
  });
  await page.goto("/analysis?view=input");
  await page.getByRole("button", { name: "다시 분석", exact: true }).click();
  await expect.poll(() => postSent).toBe(true);
  try {
    await page.getByRole("button", { name: "분석 시작", exact: true }).click();
    await expectSteps(page, -1);
    await expect(list(page).locator("[aria-valuenow]")).toHaveCount(0);
  } finally {
    finishPost();
  }
  await expect.poll(() => readsAfterPost).toBeGreaterThan(0);
  await expectSteps(page, -1);
  await expect(list(page).locator("[aria-valuenow]")).toHaveCount(0);
});

for (const savedGithub of [false, true]) {
  test(`PDF-only processing preserves its progress screen (saved GitHub result: ${savedGithub})`, async ({
    page,
  }) => {
    await mockReading(page, () => ({
      job: null,
      profile: savedGithub ? profile : null,
    }));
    let finish!: () => void;
    const pending = new Promise<void>((resolve) => {
      finish = resolve;
    });
    await page.route("**/api/documents", async (route) => {
      await pending;
      return route.fulfill({ json: { workspace: {} } });
    });
    await page.goto("/analysis?view=input");
    await expect(page.getByLabel("GitHub 개인 계정 URL")).toBeVisible();
    await page.getByLabel("PDF 이력서 추가").setInputFiles({
      name: "synthetic.pdf",
      mimeType: "application/pdf",
      buffer: Buffer.from("%PDF-1.4 synthetic"),
    });
    await page.getByRole("button", { name: "분석 시작" }).click();
    try {
      const panel = page.getByRole("region", { name: "분석 진행 중" });
      await expect(panel.locator(".analysis-run-indicator")).toBeVisible();
      await expect(panel.getByRole("status")).toContainText(
        "1개 중 0개 처리 완료",
      );
      await expect(list(page)).toHaveCount(0);
      await expect(panel.getByText("분석 완료", { exact: true })).toHaveCount(
        savedGithub ? 1 : 0,
      );
    } finally {
      finish();
    }
    await expect(
      page.getByRole("heading", { name: "PDF 분석 완료" }),
    ).toBeVisible();
  });
}

for (const width of [1280, 375]) {
  test(`quota layout fits ${width}px and preserves accessible state with reduced motion`, async ({
    page,
  }, testInfo) => {
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ reducedMotion: "reduce" });
    let current = job(quota, { done: 3, total: 5 });
    await mockReading(page, () => ({ job: current, profile: null }));
    await page.goto(path);
    await expectSteps(page, 2, "대기 중");
    const panel = page.getByRole("region", { name: "분석 진행 중" });
    await expect(
      panel.getByRole("heading", { name: "분석 진행 중" }),
    ).toBeFocused();
    await expect(panel.locator(".analysis-run-indicator")).toHaveCount(0);
    expect(
      await panel.evaluate((el) => {
        const parent = el.getBoundingClientRect();
        return (
          [...el.querySelectorAll("li span, [role=progressbar]")].every(
            (node) => {
              const rect = node.getBoundingClientRect();
              return (
                rect.left >= parent.left &&
                rect.right <= parent.right &&
                node.scrollWidth <= node.clientWidth + 1
              );
            },
          ) && document.documentElement.scrollWidth <= innerWidth
        );
      }),
    ).toBe(true);
    await expect(bar(page, "호출 한도 대기")).toHaveCSS(
      "animation-name",
      "none",
    );
    expect(
      (
        await new AxeBuilder({ page })
          .include(".analysis-run-view")
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze()
      ).violations,
    ).toEqual([]);
    await panel.screenshot({
      path: testInfo.outputPath(`analysis-progress-${width}.png`),
    });
    current = job("레포 찾기", null);
    await page.reload();
    const discovery = bar(page, "레포 찾기");
    await expectSteps(page, 0);
    await expect(discovery).toHaveCSS("animation-name", "none");
    await page.emulateMedia({ reducedMotion: "no-preference" });
    await expect(discovery).not.toHaveCSS("animation-name", "none");
  });
}

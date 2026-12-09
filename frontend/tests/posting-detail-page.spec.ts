import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import type {
  PostingDetailEvaluation,
  PostingDetailItem,
} from "@/types/posting-detail";
import {
  buildPostingEvidenceHarness,
  mockComparison,
  openPostingEvidenceHarness,
} from "./helpers/posting-evidence-harness";

const jobId = "be:73";
const entry = "/jobs?job=be%3A73&view=stats";
const route = "/comparison/detail-evidence?jobId=be%3A73";
const endpoint = "**/api/lv-stat/posting-detail*";
const criteria = [
  {
    seq: 1,
    focus: "합성 항목 가",
    criterion: "합성 평가 기준 가",
    reason: "합성 선정 이유",
  },
  { seq: 2, focus: "합성 항목 나", criterion: "합성 평가 기준 나" },
];
const items: PostingDetailItem[] = [
  {
    ...criteria[1],
    score: 100,
    coverage: "full",
    gaps: [],
    evidence: [
      {
        id: "e0001",
        kind: "code_metric",
        category: "B",
        label: "합성 측정값 (일부 확인)",
        value: 12,
        level: 2,
        unit: "개",
        sources: [
          { name: "합성 출처", href: "https://github.com/example/example" },
        ],
      },
    ],
  },
  {
    ...criteria[0],
    score: 0,
    coverage: "none",
    gaps: ["직접 구현한 근거"],
    evidence: [],
  },
];
const checked = { "x-lv-member-checked": "1" };
const contextKey = "c".repeat(64);
const completed: PostingDetailEvaluation = {
  jobId,
  contextKey,
  status: "complete",
  items,
};
const zeroExplanation = "분석 자료에서 해당 기준의 근거를 확인하지 못했어요.";
const recheck = (page: Page) =>
  card(page).getByRole("button", { name: "다시 확인" });
const card = (page: Page) =>
  page.getByRole("region", { name: "공고별 세부 역량" });
const switchJob = (page: Page) =>
  page.evaluate(() => {
    history.pushState(null, "", "?job=be%3A74&view=stats");
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
let harness: Awaited<ReturnType<typeof buildPostingEvidenceHarness>>;
test.beforeAll(async () => {
  harness = await buildPostingEvidenceHarness(true);
});
async function setup(
  page: Page,
  fixture: Parameters<typeof mockComparison>[1] = {},
  focus = criteria,
) {
  await mockComparison(page, fixture);
  await page.route("**/api/jobs/focus?*", (r) =>
    r.fulfill({ json: { items: focus } }),
  );
}

for (const width of [375, 1440]) {
  test(`${width}px에서 LV 0과 LV 5를 표시하고 같은 공고에서 평가 근거를 연다`, async ({
    page,
  }, info) => {
    await page.setViewportSize({ width, height: 900 });
    await setup(page);
    const methods: string[] = [];
    await page.route(endpoint, (r) => {
      methods.push(r.request().method());
      return r.fulfill({ headers: checked, json: { evaluation: completed } });
    });
    await openPostingEvidenceHarness(page, harness, entry);
    for (const item of items) {
      const meter = card(page).getByRole("meter", { name: item.focus });
      await expect(meter).toHaveAttribute("aria-valuemax", "5");
      await expect(meter).toHaveAttribute("aria-valuenow", String(item.score! / 20));
    }
    await expect(card(page)).toContainText("LV 0.0 / 5");
    await expect(card(page)).toContainText("LV 5.0 / 5");
    await expect(card(page)).not.toContainText(/\d+점|\/ 100/);
    await expect(
      card(page).getByRole("meter", { name: criteria[0].focus }),
    ).toHaveAccessibleDescription(zeroExplanation);
    await expect(
      card(page).getByText(zeroExplanation, { exact: true }),
    ).toHaveCount(1);
    const button = card(page).getByRole("button", {
      name: "공고별 세부 역량 근거",
    });
    await expect(button).toHaveAttribute("aria-expanded", "false");
    const outer = (await card(page).boundingBox())!;
    const inner = (await button.boundingBox())!;
    for (const gap of [
      outer.x + outer.width - inner.x - inner.width,
      outer.y + outer.height - inner.y - inner.height,
    ]) {
      expect(gap).toBeGreaterThan(0);
      expect(gap).toBeLessThanOrEqual(32);
    }
    await page.evaluate(() => document.fonts.ready);
    expect(
      (
        await new AxeBuilder({ page })
          .include(".posting-detail-card")
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze()
      ).violations,
    ).toEqual([]);
    await card(page).screenshot({ path: info.outputPath("detail-gauge.png") });
    await button.click();
    await expect(page).toHaveURL(entry);
    await expect(button).toHaveAttribute("aria-expanded", "true");
    const first = page.getByRole("button", { name: /합성 항목 가.*LV 0\.0/ });
    await first.press("Enter");
    const detail = page.locator(".evidence-detail");
    await expect(detail).toContainText("합성 평가 기준 가");
    await expect(detail).toContainText("LV 0.0 / 5");
    await expect(detail).toContainText("직접 구현한 근거");
    await page
      .getByRole("button", { name: /합성 항목 나.*LV 5\.0/ })
      .press("Enter");
    await expect(detail).toContainText("합성 평가 기준 나");
    await expect(detail).toContainText("LV 5.0 / 5");
    await expect(detail).toContainText("합성 측정값 (일부 확인)");
    await expect(detail).toContainText("12개");
    await expect(
      page.getByText("합성 선정 이유", { exact: true }),
    ).toBeVisible();
    await expect(
      detail.getByRole("link", { name: "합성 출처" }),
    ).toHaveAttribute("href", "https://github.com/example/example");
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
    await page
      .locator("main")
      .screenshot({ path: info.outputPath("detail-evidence.png") });
    await button.click();
    await expect(detail).toHaveCount(0);
    await expect(card(page).getByRole("meter")).toHaveCount(2);
    expect(new Set(methods)).toEqual(new Set(["GET"]));
  });
}

test("세부 기준이 먼저 도착하면 내 LV 조회를 기다리는 동안에도 세부 역량 카드에 로딩을 표시한다", async ({
  page,
}) => {
  await setup(page);
  const savedLevels = Promise.withResolvers<void>();
  await page.route("**/api/jobs/my-levels?*", async (r) => {
    await savedLevels.promise;
    await r.fallback();
  });
  const methods: string[] = [];
  await page.route(endpoint, (r) => {
    methods.push(r.request().method());
    return r.fulfill({ headers: checked, json: { evaluation: completed } });
  });
  await openPostingEvidenceHarness(page, harness, entry);
  try {
    const loading = card(page).getByRole("status");
    await expect(loading).toContainText("로딩 중");
    await expect(loading.locator(".loading-ring")).toBeVisible();
    await expect(card(page).getByRole("meter")).toHaveCount(0);
    expect(methods).toEqual([]);
  } finally {
    savedLevels.resolve();
  }
  await expect(card(page).getByRole("meter")).toHaveCount(2);
  await expect(card(page).getByRole("status")).toHaveCount(0);
  expect(new Set(methods)).toEqual(new Set(["GET"]));
});

test("처음에만 예약하고 진행 중에 5초마다 조회하며 실패한 평가를 클릭으로 재시도한다", async ({
  page,
}) => {
  await setup(page);
  const requests: string[] = [];
  const firstRead = Promise.withResolvers<void>();
  const retryReply = Promise.withResolvers<void>();
  let status: PostingDetailEvaluation["status"] = "absent";
  await page.clock.install();
  await page.route(endpoint, async (r) => {
    const req = r.request();
    requests.push(req.method());
    if (requests.length === 1) await firstRead.promise;
    if (req.method() === "POST") {
      expect(req.postDataJSON()).toEqual(
        status === "failed" ? { jobId, retry: true } : { jobId },
      );
      if (status === "failed") await retryReply.promise;
      status = status === "failed" ? "complete" : "queued";
    }
    return r.fulfill({
      headers: checked,
      json: {
        evaluation: {
          jobId,
          contextKey,
          status,
          items: status === "complete" ? items : criteria,
          ...(status === "failed" && { message: "평가가 중단됐어요." }),
        },
      },
    });
  });
  await openPostingEvidenceHarness(page, harness, entry);
  const loading = card(page).locator(".loading-spinner");
  try {
    await expect(loading).toContainText("로딩 중");
    await expect(loading).toContainText("평가 상태를 확인하고 있어요.");
    await expect(loading.locator(".loading-ring")).toBeVisible();
  } finally {
    firstRead.resolve();
  }
  await expect(loading).toContainText("평가 대기 중");
  await expect(card(page).getByRole("meter")).toHaveCount(0);
  expect(requests).toEqual(["GET", "POST"]);
  status = "running";
  await page.clock.fastForward(5000);
  await expect(loading).toContainText("평가 중");
  status = "failed";
  await page.clock.fastForward(5000);
  await expect(card(page)).toContainText("평가가 중단됐어요.");
  await expect(loading).toHaveCount(0);
  await page.clock.fastForward(15000);
  expect(requests).toEqual(["GET", "POST", "GET", "GET"]);
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(card(page)).toContainText("평가가 중단됐어요.");
  await card(page).getByRole("button", { name: "평가 다시 시도" }).click();
  try {
    await expect(loading).toContainText("로딩 중");
  } finally {
    retryReply.resolve();
  }
  await expect(card(page).getByRole("meter")).toHaveCount(2);
  await expect(loading).toHaveCount(0);
  expect(requests).toEqual(["GET", "POST", "GET", "GET", "GET", "POST"]);
});

test("창에 복귀해도 이미 접수한 평가를 다시 예약하지 않는다", async ({
  page,
}) => {
  await setup(page);
  const requests: string[] = [];
  await page.route(endpoint, (r) => {
    const method = r.request().method();
    requests.push(method);
    return r.fulfill({
      headers: checked,
      json: {
        evaluation: {
          jobId,
          contextKey,
          status: method === "POST" ? "queued" : "absent",
          items: criteria,
        },
      },
    });
  });
  await openPostingEvidenceHarness(page, harness, entry);
  await expect(card(page)).toContainText("평가 대기 중");
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect.poll(() => requests.length).toBe(3);
  await expect(card(page)).toContainText("평가 전");
  expect(requests).toEqual(["GET", "POST", "GET"]);
});

test("공고를 바꾼 뒤 늦게 도착한 답과 기준이 교체된 답의 점수를 숨긴다", async ({
  page,
}) => {
  await setup(page);
  const delayed = Promise.withResolvers<void>();
  const started = Promise.withResolvers<void>();
  await page.route(endpoint, async (r) => {
    const id = new URL(r.request().url()).searchParams.get("jobId");
    if (id === jobId) {
      started.resolve();
      await delayed.promise;
    }
    await r.fulfill({
      headers: checked,
      json: {
        evaluation: {
          ...completed,
          jobId: id,
          items:
            id === jobId
              ? items
              : items.map((i) => ({ ...i, criterion: "합성 교체 기준" })),
        },
      },
    });
  });
  await openPostingEvidenceHarness(page, harness, entry);
  await started.promise;
  await switchJob(page);
  delayed.resolve();
  await expect(card(page)).toContainText("기준이 바뀌었어요");
  await expect(card(page).getByRole("meter")).toHaveCount(0);
  await expect(card(page).getByRole("link")).toHaveCount(0);
});

test("PDF 추출만 있는 회원은 세부 기준에서 GitHub 코드 분석 안내를 보고 평가를 접수하지 않는다", async ({
  page,
}) => {
  await setup(page);
  let codeReady = false;
  await page.route("**/api/jobs/my-levels?*", (r) =>
    codeReady
      ? r.fallback()
      : r.fulfill({ status: 503, json: { error: "사용자 LV 저장소 미연결" } }),
  );
  const doc = "00000000-0000-4000-8000-000000000003";
  await page.route("**/api/career", (r) =>
    r.fulfill({
      json: {
        workspace: {
          documents: [
            { id: doc, name: "합성 PDF", at: "2030-01-01T00:00:00Z" },
          ],
          runs: [
            {
              id: "00000000-0000-4000-8000-000000000004",
              sourceId: "document:" + doc,
              title: "합성 PDF",
              findings: [],
              at: "2030-01-01T00:00:00Z",
            },
          ],
        },
      },
    }),
  );
  const methods: string[] = [];
  await page.route(endpoint, (r) => {
    const method = r.request().method();
    methods.push(method);
    return r.fulfill({
      headers: checked,
      json: {
        evaluation:
          method === "POST"
            ? completed
            : { jobId, contextKey, status: "absent", items: criteria },
      },
    });
  });
  await openPostingEvidenceHarness(page, harness, entry);
  await expect(card(page).getByRole("status")).toContainText(
    /GitHub 코드 분석이 필요/,
  );
  await expect(card(page)).not.toContainText("평가 대기");
  await expect(card(page).getByRole("meter")).toHaveCount(0);
  await expect(
    card(page).getByRole("button", { name: "공고별 세부 역량 근거" }),
  ).toBeVisible();
  expect(methods).not.toContain("POST");
  codeReady = true;
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(card(page).getByRole("meter")).toHaveCount(2);
  expect(methods.filter((method) => method === "POST")).toHaveLength(1);
});

test("비회원·모의 자료·미등록·공고 내용 탭과 세부 기준 없는 공고는 평가를 요청하지 않는다", async ({
  page,
}) => {
  const requests: string[] = [];
  await page.route(endpoint, (r) => {
    requests.push(r.request().method());
    return r.fulfill({ headers: checked, json: { evaluation: completed } });
  });
  for (const [fixture, url, member, focus] of [
    [{}, entry, false, criteria],
    [{ simulated: true }, entry, true, criteria],
    [{ source: "NONE" }, entry, true, criteria],
    [{ dummyJob: true }, entry, true, criteria],
    [{ exampleKeywords: true }, entry, true, criteria],
    [{}, entry, true, []],
    [{}, "/jobs?job=be%3A73&view=posting", true, criteria],
  ] as const) {
    await setup(page, fixture, [...focus]);
    await openPostingEvidenceHarness(page, harness, url, member);
    if (!focus.length) {
      await expect(
        page.getByRole("heading", { name: "공고별 LV 비교", exact: true }),
      ).toBeVisible();
      await expect(card(page)).toHaveCount(0);
      const comparison = page.locator(".posting-competencies");
      const radar = comparison.locator(".posting-radar-card");
      const [comparisonBox, radarBox] = await Promise.all([
        comparison.boundingBox(),
        radar.boundingBox(),
      ]);
      expect(radarBox!.width).toBeCloseTo(comparisonBox!.width, 1);
      continue;
    }
    await expect(
      page.getByRole("heading", {
        name: url.endsWith("posting") ? "채용 공고 상세" : "공고별 세부 역량",
        exact: true,
      }),
    ).toBeAttached();
    await expect(card(page).getByRole("link")).toHaveCount(0);
    await expect(card(page).getByText(zeroExplanation)).toHaveCount(0);
  }
  expect(requests).toEqual([]);
});

test("근거 직행은 조회만 수행하고 미평가·삭제·접근 불가 상태를 구별한다", async ({
  page,
}) => {
  const requests: string[] = [];
  const samples = [
    {
      status: 200,
      json: {
        evaluation: { jobId, contextKey, status: "absent", items: criteria },
      },
      message: "평가 전",
    },
    {
      status: 200,
      json: { evaluation: { jobId, status: "no_analysis", items: criteria } },
      message: "분석",
    },
    {
      status: 200,
      json: {
        evaluation: {
          jobId,
          status: "unavailable",
          items: criteria,
          message: "평가 작업자가 연결되지 않았어요.",
        },
      },
      message: "작업자가 연결되지 않았어요",
    },
    { status: 403, json: {}, message: "이 계정" },
  ];
  for (const sample of samples) {
    await page.route(endpoint, (r) => {
      requests.push(r.request().method());
      return r.fulfill({ status: sample.status, json: sample.json });
    });
    await openPostingEvidenceHarness(page, harness, route);
    await expect(page.locator(".evidence-message")).toContainText(
      sample.message,
    );
    await expect(page.locator(".evidence-detail")).toHaveCount(0);
  }
  // StrictMode가 첫 마운트에 보낸 뒤 취소한 GET도 브라우저에 도달할 수 있다.
  expect(new Set(requests)).toEqual(new Set(["GET"]));
});

test("회원이 바뀌거나 공고 내용 탭으로 이동한 후에는 늦은 조회로 평가를 접수하지 않는다", async ({
  page,
}) => {
  for (const leave of ["account", "posting"] as const) {
    await setup(page);
    const pending = Promise.withResolvers<void>();
    const started = Promise.withResolvers<void>();
    const methods: string[] = [];
    await page.route(endpoint, async (route) => {
      methods.push(route.request().method());
      started.resolve();
      await pending.promise;
      await route.fulfill({
        headers: checked,
        json: {
          evaluation: { jobId, contextKey, status: "absent", items: criteria },
        },
      });
    });
    await openPostingEvidenceHarness(page, harness, entry);
    await started.promise;
    try {
      if (leave === "account") {
        await page.route("**/api/account", (r) =>
          r.fulfill({ json: { user: null, guest: false } }),
        );
        await page.evaluate(() =>
          window.dispatchEvent(new Event("career:account")),
        );
        await expect(
          page.getByRole("heading", { name: "개인 역량 분석", exact: true }),
        ).toBeVisible();
      } else {
        await page.evaluate(() => {
          history.pushState(null, "", "?job=be%3A73&view=posting");
          window.dispatchEvent(new PopStateEvent("popstate"));
        });
        await expect(card(page)).toHaveCount(0);
      }
    } finally {
      pending.resolve();
    }
    await expect(page.getByRole("meter")).toHaveCount(0);
    expect(methods).toEqual(["GET"]);
  }
});

test("권한과 공고 번호를 확인하고 로그인 후 같은 세부 근거로 돌려보낸다", async ({
  page,
}) => {
  await page.route("**/sign-in?*", (r) => r.fulfill({ body: "합성 로그인" }));
  for (const [url, destination] of [
    [route, route],
    ["/comparison/detail-evidence?jobId=be%3A73&jobId=be%3A74", "/comparison"],
  ]) {
    await openPostingEvidenceHarness(page, harness, url, false);
    await expect(page).toHaveURL(/\/sign-in\?/);
    expect(new URL(page.url()).searchParams.get("next")).toBe(destination);
  }
  await openPostingEvidenceHarness(
    page,
    harness,
    "/comparison/detail-evidence?jobId=be%3A0",
  );
  await expect(page.getByRole("link", { name: "공고 선택하기" })).toBeVisible();
  await expect(
    page.getByRole("link", { name: "비교 화면으로" }),
  ).toHaveAttribute("href", "/comparison");
});

test("이전 회원의 근거를 지우고 세부 평가의 최신 상태만 표시한다", async ({
  page,
}) => {
  await page.route(endpoint, (r) =>
    r.fulfill({ headers: checked, json: { evaluation: completed } }),
  );
  await openPostingEvidenceHarness(page, harness, route);
  await expect(page.locator(".evidence-detail")).toContainText(
    "합성 평가 기준 가",
  );
  const pending = Promise.withResolvers<void>();
  await page.route(endpoint, async (r) => {
    await pending.promise;
    await r.fulfill({
      headers: checked,
      json: { evaluation: { jobId, status: "no_analysis", items: criteria } },
    });
  });
  await page.evaluate(() => window.dispatchEvent(new Event("career:account")));
  try {
    await expect(page.locator(".evidence-detail")).toHaveCount(0);
    await expect(page.getByRole("status")).toContainText("로딩 중");
  } finally {
    pending.resolve();
  }
  await expect(page.locator(".evidence-message")).toContainText(
    "GitHub 분석 자료가 없어요",
  );
});

test("차단·작업자 중단·설정 꺼짐과 조회 실패를 0점으로 처리하지 않는다", async ({
  page,
}) => {
  await setup(page);
  const scenarios = [
    ["blocked", "승인된 평가 예산을 모두 사용했어요."],
    ["unavailable", "세부 역량 평가를 준비 중이에요."],
    ["unavailable", "평가 서비스에 연결하지 못했어요."],
  ] as const;
  const methods: string[] = [];
  for (const [status, message] of scenarios) {
    await page.route(endpoint, (r) => {
      methods.push(r.request().method());
      return r.fulfill({
        headers: checked,
        json: { evaluation: { jobId, status, items: criteria, message } },
      });
    });
    await openPostingEvidenceHarness(page, harness, entry);
    await expect(card(page)).toContainText(message);
    await expect(card(page)).not.toContainText(/미평가|평가 대기/);
    await expect(card(page).locator(".loading-ring")).toHaveCount(0);
    await expect(card(page).getByRole("meter")).toHaveCount(0);
    await expect(card(page).getByRole("link")).toHaveCount(0);
    await expect(card(page).getByText(zeroExplanation)).toHaveCount(0);
    await expect(recheck(page)).toHaveCount(
      status === "unavailable" ? 1 : 0,
    );
  }
  expect(methods).toEqual(scenarios.map(() => "GET"));
});

test("명시적으로 재시도한 회원이 창에 복귀하면 서버에 결과가 없어도 다시 접수하지 않는다", async ({
  page,
}) => {
  await setup(page);
  let afterRetry = false;
  const requests: string[] = [];
  await page.route(endpoint, (r) => {
    const method = r.request().method();
    requests.push(method);
    if (method === "POST") afterRetry = true;
    return r.fulfill({
      headers: checked,
      json: {
        evaluation: {
          jobId,
          contextKey,
          status:
            method === "POST" ? "queued" : afterRetry ? "absent" : "failed",
          items: criteria,
        },
      },
    });
  });
  await openPostingEvidenceHarness(page, harness, entry);
  await card(page).getByRole("button", { name: "평가 다시 시도" }).click();
  await expect(card(page)).toContainText("평가 대기 중");
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(
    card(page).getByRole("button", { name: "평가 시작" }),
  ).toBeVisible();
  expect(requests).toEqual(["GET", "POST", "GET"]);
});

test("창 복귀 뒤 같은 회원의 같은 기준에만 키보드 초점을 돌려준다", async ({
  page,
}) => {
  await page.route(endpoint, (r) =>
    r.fulfill({ headers: checked, json: { evaluation: completed } }),
  );
  await openPostingEvidenceHarness(page, harness, route);
  const second = page.getByRole("button", { name: /합성 항목 나.*LV 5\.0/ });
  const back = page.getByRole("link", { name: "비교 화면으로" });
  for (const scenario of [
    "restore",
    "move",
    "move-and-blur",
    "account",
    "criterion",
  ] as const) {
    await second.press("Enter");
    await expect(second).toBeFocused();
    const pending = Promise.withResolvers<void>();
    const nextItems =
      scenario === "criterion"
        ? items.map((i) => ({ ...i, criterion: "합성 변경 기준" }))
        : items;
    await page.route(endpoint, async (r) => {
      await pending.promise;
      await r.fulfill({
        headers: checked,
        json: { evaluation: { ...completed, items: nextItems } },
      });
    });
    try {
      await page.evaluate(() => window.dispatchEvent(new Event("focus")));
      await expect(second).toHaveCount(0);
      if (scenario === "move" || scenario === "move-and-blur")
        await back.focus();
      if (scenario === "move-and-blur") await back.blur();
      if (scenario === "account")
        await page.evaluate(() =>
          window.dispatchEvent(new Event("career:account")),
        );
    } finally {
      pending.resolve();
    }
    await expect(second).toBeVisible();
    if (scenario === "restore") await expect(second).toBeFocused();
    else if (scenario === "move") await expect(back).toBeFocused();
    else await expect(page.locator("body")).toBeFocused();
  }
});

test("복구 가능한 차단만 회원의 재시도 클릭으로 접수한다", async ({ page }) => {
  await setup(page);
  const requests: string[] = [];
  await page.route(endpoint, (r) => {
    const method = r.request().method();
    requests.push(method);
    if (method === "POST")
      expect(r.request().postDataJSON()).toEqual({ jobId, retry: true });
    return r.fulfill({
      headers: checked,
      json: {
        evaluation:
          method === "POST"
            ? completed
            : {
                jobId,
                contextKey,
                status: "blocked",
                retryable: true,
                items: criteria,
                message: "평가 예산을 확인해 주세요.",
              },
      },
    });
  });
  await openPostingEvidenceHarness(page, harness, entry);
  const retry = card(page).getByRole("button", { name: "평가 다시 시도" });
  await expect(retry).toBeVisible();
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect.poll(() => requests.slice()).toEqual(["GET", "GET"]);
  await retry.press("Enter");
  await expect(card(page).getByRole("meter")).toHaveCount(2);
  expect(requests).toEqual(["GET", "GET", "POST"]);
});

test("대기열 포화와 회원 요청 한도를 구별하고 임의 서버 오류를 노출하지 않는다", async ({
  page,
}) => {
  await setup(page);
  for (const [status, error, message] of [
    [
      503,
      "평가 대기가 많아요. 잠시 뒤 다시 시도해 주세요.",
      "평가 대기가 많아요. 잠시 뒤 다시 시도해 주세요.",
    ],
    [
      429,
      "요청이 많습니다. 15분 후 다시 시도해 주세요.",
      "15분 후 다시 시도해 주세요.",
    ],
    [503, "합성 내부 오류", "세부 역량 평가를 불러오지 못했어요."],
  ] as const) {
    await page.route(endpoint, (r) =>
      r.fulfill(
        r.request().method() === "GET"
          ? {
              headers: checked,
              json: {
                evaluation: {
                  jobId,
                  contextKey,
                  status: "absent",
                  items: criteria,
                },
              },
            }
          : { status, json: { error } },
      ),
    );
    await openPostingEvidenceHarness(page, harness, entry);
    await expect(card(page)).toContainText(message);
    await expect(card(page)).not.toContainText("합성 내부 오류");
  }
});

test("다른 탭에서 회원이 바뀌면 창 복귀 때 이전 선택과 초점을 지운다", async ({
  page,
}) => {
  const methods: string[] = [];
  await page.route(endpoint, (r) => {
    methods.push(r.request().method());
    return r.fulfill({ headers: checked, json: { evaluation: completed } });
  });
  await openPostingEvidenceHarness(page, harness, route);
  const second = page.getByRole("button", { name: /합성 항목 나.*LV 5\.0/ });
  const first = page.getByRole("button", { name: /합성 항목 가.*LV 0\.0/ });
  // 다른 탭의 로그인은 현재 탭에 career:account 이벤트를 보내지 않는다.
  for (const phase of ["changed", "same", "unknown"] as const) {
    await second.press("Enter");
    await expect(second).toBeFocused();
    const allowAccount = Promise.withResolvers<void>();
    const evaluationRead = Promise.withResolvers<void>();
    await page.route("**/api/account", async (r) => {
      await allowAccount.promise;
      await r.fulfill(
        phase === "unknown"
          ? { status: 503, json: {} }
          : { json: { user: { id: "member-b" }, guest: false } },
      );
    });
    await page.route(endpoint, async (r) => {
      methods.push(r.request().method());
      await r.fulfill({ headers: checked, json: { evaluation: completed } });
      evaluationRead.resolve();
    });
    try {
      await page.evaluate(() => window.dispatchEvent(new Event("focus")));
      await evaluationRead.promise;
      await expect(second).toHaveCount(0);
    } finally {
      allowAccount.resolve();
    }
    if (phase === "same") {
      await expect(second).toHaveAttribute("aria-pressed", "true");
      await expect(second).toBeFocused();
    } else {
      await expect(first).toHaveAttribute("aria-pressed", "true");
      await expect(second).not.toBeFocused();
    }
  }
  expect(new Set(methods)).toEqual(new Set(["GET"]));
});

for (const failure of [
  "503",
  "형식 오류",
  "기준 누락",
  "LV 장애",
  "LV 503",
  "LV 출처 누락",
] as const) {
  test(`${failure}에서 카드로 현재 기준과 LV 출처를 다시 확인해야 점수를 표시한다`, async ({
    page,
  }) => {
    await setup(page);
    let failed = true;
    const methods: string[] = [];
    await page.route(
      failure.startsWith("LV")
        ? "**/api/jobs/my-levels?*"
        : "**/api/jobs/focus?*",
      (r) => {
        if (!failed) return r.fallback();
        if (failure === "LV 출처 누락")
          return r.fulfill({
            headers: checked,
            json: {
              source: "LV_STAT",
              levels: [],
              sources: [{ kind: "GITHUB" }],
            },
          });
        if (failure === "형식 오류") return r.fulfill({ json: {} });
        if (failure === "기준 누락")
          return r.fulfill({
            json: { items: [{ seq: 1, focus: "합성 항목" }] },
          });
        return r.fulfill({
          status: failure.endsWith("503") ? 503 : 502,
          json: {},
        });
      },
    );
    await page.route(endpoint, (r) => {
      methods.push(r.request().method());
      return r.fulfill({ headers: checked, json: { evaluation: completed } });
    });
    await openPostingEvidenceHarness(page, harness, entry);
    await expect(card(page)).toContainText(
      failure.startsWith("LV") ? "LV를 불러오지 못" : "세부 역량을 불러오지 못",
    );
    if (failure.startsWith("LV"))
      await expect(
        page.getByRole("heading", { name: "분석 자료 미등록" }),
      ).toHaveCount(0);
    await expect(recheck(page)).toBeVisible();
    expect(methods).toEqual([]);
    failed = false;
    await recheck(page).press("Enter");
    await expect(card(page).getByRole("meter")).toHaveCount(2);
    expect(methods).toEqual(["GET"]);
  });
}

for (const rejection of [409, 503]) {
  test(`접수 ${rejection} 뒤 다시 확인 한 번으로 조회하고 비어 있을 때만 접수한다`, async ({
    page,
  }) => {
    await setup(page);
    await page.clock.install();
    const methods: string[] = [];
    let available = false;
    await page.route(endpoint, (r) => {
      const method = r.request().method();
      methods.push(method);
      if (method === "POST" && !available)
        return r.fulfill({
          status: rejection,
          json: { error: "평가 대기가 많아요. 잠시 뒤 다시 시도해 주세요." },
        });
      return r.fulfill({
        headers: checked,
        json: {
          evaluation: {
            jobId,
            contextKey,
            status: method === "POST" ? "queued" : "absent",
            items: criteria,
          },
        },
      });
    });
    await openPostingEvidenceHarness(page, harness, entry);
    await expect(recheck(page)).toBeVisible();
    await page.clock.fastForward(20000);
    expect(methods).toEqual(["GET", "POST"]);
    available = true;
    await recheck(page).click();
    await expect(card(page)).toContainText("평가 대기 중");
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await expect(card(page)).toContainText("평가 전");
    expect(methods).toEqual(["GET", "POST", "GET", "POST", "GET"]);
  });
}

test("접수 응답이 유실되면 현재 상태를 조회하고 이미 접수된 평가는 재요청하지 않는다", async ({
  page,
}) => {
  await setup(page);
  const methods: string[] = [];
  let accepted = false;
  await page.route(endpoint, (r) => {
    const method = r.request().method();
    methods.push(method);
    if (method === "POST") {
      accepted = true;
      return r.abort("connectionreset");
    }
    return r.fulfill({
      headers: checked,
      json: {
        evaluation: {
          jobId,
          contextKey,
          status: accepted ? "running" : "absent",
          items: criteria,
        },
      },
    });
  });
  await openPostingEvidenceHarness(page, harness, entry);
  await expect(recheck(page)).toBeVisible();
  await recheck(page).click();
  await expect(card(page)).toContainText("평가 중이에요");
  expect(methods).toEqual(["GET", "POST", "GET"]);
});

test("같은 GitHub 분석 시각에 PDF 문맥이 바뀌면 새 문맥만 한 번 접수한다", async ({
  page,
}) => {
  await setup(page);
  const methods: string[] = [];
  let contextKey = "a".repeat(64);
  await page.route(endpoint, (r) => {
    const method = r.request().method();
    methods.push(method);
    const first = methods.length === 1;
    return r.fulfill({
      headers: checked,
      json: {
        evaluation: {
          jobId,
          contextKey,
          analyzedAt: "2026-01-03T00:00:00Z",
          status: first ? "complete" : method === "POST" ? "queued" : "absent",
          items: first ? items : criteria,
        },
      },
    });
  });
  await openPostingEvidenceHarness(page, harness, entry);
  await expect(card(page).getByRole("meter")).toHaveCount(2);
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(card(page)).toContainText("평가 전");
  contextKey = "b".repeat(64);
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(card(page)).toContainText("평가 대기 중");
  await expect(card(page).getByRole("meter")).toHaveCount(0);
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(card(page)).toContainText("평가 전");
  expect(methods).toEqual(["GET", "GET", "GET", "POST", "GET"]);
});

for (const location of ["카드", "근거"] as const) {
  test(`${location}에서 작업자·분석 변경 안내 후 조회만으로 완료 결과를 복구한다`, async ({
    page,
  }) => {
    await setup(page);
    const methods: string[] = [];
    let recovered = false;
    await page.route(endpoint, (r) => {
      methods.push(r.request().method());
      return r.fulfill({
        headers: checked,
        json: {
          evaluation: recovered
            ? completed
            : {
                jobId,
                status: "unavailable",
                message: "기준이나 분석 자료가 바뀌었어요.",
                items: criteria,
              },
        },
      });
    });
    await openPostingEvidenceHarness(
      page,
      harness,
      location === "카드" ? entry : route,
    );
    const message =
      location === "카드" ? card(page) : page.locator(".evidence-message");
    await expect(message).toContainText("분석 자료가 바뀌었어요.");
    const recover = message.getByRole("button", { name: "다시 확인" });
    await expect(recover).toBeVisible();
    recovered = true;
    await recover.press("Enter");
    if (location === "카드")
      await expect(card(page).getByRole("meter")).toHaveCount(2);
    else await expect(page.locator(".evidence-detail")).toContainText("LV 0.0 / 5");
    expect(
      methods.filter((method) => method === "GET").length,
    ).toBeGreaterThanOrEqual(2);
    expect(methods).not.toContain("POST");
  });
}

test("진행 중 조회 오류에서 다시 확인하면 완료 점수만 읽는다", async ({
  page,
}) => {
  await setup(page);
  await page.clock.install();
  const methods: string[] = [];
  let recovered = false;
  await page.route(endpoint, (r) => {
    methods.push(r.request().method());
    if (methods.length === 1)
      return r.fulfill({
        headers: checked,
        json: { evaluation: { jobId, status: "queued", items: criteria } },
      });
    if (!recovered) return r.fulfill({ status: 503, json: {} });
    return r.fulfill({ headers: checked, json: { evaluation: completed } });
  });
  await openPostingEvidenceHarness(page, harness, entry);
  await expect(card(page)).toContainText("평가 대기 중");
  await page.clock.fastForward(5000);
  await expect(recheck(page)).toBeVisible();
  await page.clock.fastForward(15000);
  expect(methods).toEqual(["GET", "GET"]);
  recovered = true;
  await recheck(page).click();
  await expect(card(page).getByRole("meter")).toHaveCount(2);
  expect(methods).toEqual(["GET", "GET", "GET"]);
});

test("진행 상태를 읽는 사이 자료가 바뀌면 새 지문의 평가를 한 번만 접수한다", async ({
  page,
}) => {
  await setup(page);
  await page.clock.install();
  let key = "1".repeat(64);
  const methods: string[] = [];
  await page.route(endpoint, (r) => {
    const method = r.request().method();
    methods.push(method);
    const status =
      methods.length === 1 || method === "POST" ? "queued" : "absent";
    return r.fulfill({
      headers: checked,
      json: { evaluation: { jobId, status, contextKey: key, items: criteria } },
    });
  });
  await openPostingEvidenceHarness(page, harness, entry);
  await expect(card(page)).toContainText("평가 대기 중");
  key = "2".repeat(64);
  await page.clock.fastForward(5000);
  await expect
    .poll(() => methods.slice())
    .toEqual(["GET", "GET", "GET", "POST"]);
  await expect(card(page)).toContainText("평가 대기 중");
  await page.clock.fastForward(5000);
  await expect(card(page)).toContainText("평가 전");
  expect(methods).toEqual(["GET", "GET", "GET", "POST", "GET"]);
});

test("접수 응답을 기다리는 중 창에 복귀해도 같은 문맥을 자동 재전송하지 않는다", async ({
  page,
}) => {
  await setup(page);
  const sent = Promise.withResolvers<void>();
  const finish = Promise.withResolvers<void>();
  const methods: string[] = [];
  await page.route(endpoint, async (r) => {
    const method = r.request().method();
    methods.push(method);
    if (method === "POST") {
      sent.resolve();
      await finish.promise;
    }
    return r.fulfill({
      headers: checked,
      json: {
        evaluation: {
          jobId,
          contextKey,
          status: method === "POST" ? "queued" : "absent",
          items: criteria,
        },
      },
    });
  });
  await openPostingEvidenceHarness(page, harness, entry);
  await sent.promise;
  try {
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await expect(
      card(page).getByRole("button", { name: "평가 시작" }),
    ).toBeVisible();
    expect(methods).toEqual(["GET", "POST", "GET"]);
  } finally {
    finish.resolve();
  }
});

test("폴링 중 새 문맥이 발견돼도 현재 로그인과 출처를 잃으면 접수하지 않는다", async ({
  page,
}) => {
  await setup(page);
  await page.clock.install();
  const methods: string[] = [];
  await page.route(endpoint, (r) => {
    methods.push(r.request().method());
    const first = methods.length === 1;
    return r.fulfill({
      headers: checked,
      json: {
        evaluation: {
          jobId,
          status: first ? "queued" : "absent",
          contextKey: (first ? "1" : "2").repeat(64),
          items: criteria,
        },
      },
    });
  });
  await openPostingEvidenceHarness(page, harness, entry);
  await expect(card(page)).toContainText("평가 대기 중");
  await page.route("**/api/account", (r) =>
    r.fulfill({ json: { user: null, guest: false } }),
  );
  await page.clock.fastForward(5000);
  await expect(
    page.getByRole("heading", { name: "개인 역량 분석", exact: true }),
  ).toBeVisible();
  expect(methods).toEqual(["GET", "GET"]);
  await expect(card(page).getByRole("meter")).toHaveCount(0);
});

for (const [action, initialStatus, postStatus, verifiedKey] of [
  ["최초 접수", "absent", "complete", "2"],
  ["평가 시작", "complete", "complete", "2"],
  ["평가 다시 시도", "failed", "queued", "3"],
] as const) {
  test(`${action}의 POST 문맥이 바뀌면 현재 회원과 출처를 재조회하고 재접수하지 않는다`, async ({
    page,
  }) => {
    await setup(page);
    let started = false;
    const methods: string[] = [];
    const keyA = "1".repeat(64),
      keyB = "2".repeat(64);
    const allowAccount = Promise.withResolvers<void>();
    let accountChecks = 0;
    let levelChecks = 0;
    await page.route("**/api/jobs/my-levels?*", (r) => {
      if (started) levelChecks++;
      return r.fallback();
    });
    await page.route(endpoint, async (r) => {
      const method = r.request().method();
      methods.push(method);
      if (method === "POST") {
        started = true;
        await page.route("**/api/account", async (account) => {
          accountChecks++;
          await allowAccount.promise;
          return account.fulfill({
            json: { guest: false, user: { id: "member-b" } },
          });
        });
        // 진행 상태나 완료 점수가 다른 회원의 비교 화면에 들어오지 않아야 한다.
        return r.fulfill({
          headers: checked,
          json: {
            evaluation: {
              jobId,
              status: postStatus,
              items: postStatus === "complete" ? items : criteria,
              contextKey: keyB,
            },
          },
        });
      }
      const status = methods.length === 1 ? initialStatus : "absent";
      return r.fulfill({
        headers: checked,
        json: {
          evaluation: {
            jobId,
            status,
            contextKey: started ? verifiedKey.repeat(64) : keyA,
            items: status === "complete" ? items : criteria,
          },
        },
      });
    });
    await openPostingEvidenceHarness(page, harness, entry);
    if (action === "평가 시작") {
      await expect(card(page).getByRole("meter")).toHaveCount(2);
      await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    }
    if (action !== "최초 접수")
      await card(page).getByRole("button", { name: action }).click();
    try {
      await expect.poll(() => accountChecks).toBeGreaterThan(0);
      await expect(card(page).getByText("평가 대기 중이에요.")).toHaveCount(0);
      await expect(card(page).getByRole("meter")).toHaveCount(0);
      await expect(card(page).getByRole("link")).toHaveCount(0);
    } finally {
      allowAccount.resolve();
    }
    await expect(
      card(page).getByRole("button", { name: "평가 시작" }),
    ).toBeVisible();
    expect(levelChecks).toBe(1);
    const beforeFocus = methods.slice();
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await expect.poll(() => methods.slice()).toEqual([...beforeFocus, "GET"]);
    await expect(
      card(page).getByRole("button", { name: "평가 시작" }),
    ).toBeVisible();
    expect(methods.filter((method) => method === "POST")).toHaveLength(1);
  });
}

test("정상 미등록 응답이면 자료 등록 안내를 유지한다", async ({ page }) => {
  await setup(page, { source: "NONE" });
  await openPostingEvidenceHarness(page, harness, entry);
  const prompt = page.getByRole("heading", { name: "분석 자료 미등록" });
  await expect(prompt).toBeVisible();
  await page.route("**/api/jobs/keywords?*", (r) =>
    r.fulfill({ json: { keywords: [] } }),
  );
  await page.route("**/api/jobs/my-levels?*", (r) =>
    r.fulfill({
      status: 400,
      json: { error: "공고와 분류 버전을 확인해 주세요." },
    }),
  );
  const noVersion = page.waitForResponse(
    (response) =>
      response.url().includes("/api/jobs/my-levels?") &&
      response.status() === 400,
  );
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await noVersion;
  await expect(prompt).toBeVisible();
  await expect(card(page)).not.toContainText("LV를 불러오지 못");
});

test("같은 지문의 최초 POST 결과는 재조회 없이 한 번만 표시한다", async ({
  page,
}) => {
  await setup(page);
  const methods: string[] = [];
  let levelChecks = 0;
  await page.route("**/api/jobs/my-levels?*", (r) => {
    levelChecks++;
    return r.fallback();
  });
  await page.route(endpoint, (r) => {
    const method = r.request().method();
    methods.push(method);
    return r.fulfill({
      headers: checked,
      json: {
        evaluation: {
          ...(method === "POST"
            ? completed
            : { jobId, contextKey, status: "absent", items: criteria }),
          contextKey: "a".repeat(64),
        },
      },
    });
  });
  await openPostingEvidenceHarness(page, harness, entry);
  await expect(card(page).getByRole("meter")).toHaveCount(2);
  expect(methods).toEqual(["GET", "POST"]);
  expect(levelChecks).toBe(1);
});

for (const status of ["complete", "absent"] as const) {
  test(`최초 상세 GET의 세션이 바뀌면 ${status}인 새 회원의 점수·접수 전에 상위를 다시 읽는다`, async ({
    page,
  }) => {
    await setup(page);
    const allowAccount = Promise.withResolvers<void>();
    const first = Promise.withResolvers<void>();
    let receivedMember: string | undefined;
    const methods: string[] = [];
    const levels: (string | undefined)[] = [];
    let focusChecks = 0;
    await page.route("**/api/jobs/my-levels?*", (r) => {
      levels.push(r.request().headers()["x-lv-member"]);
      return r.fallback();
    });
    await page.route("**/api/jobs/focus?*", (r) => {
      focusChecks++;
      return r.fallback();
    });
    await page.route(endpoint, async (r) => {
      const req = r.request();
      const member = req.headers()["x-lv-member"];
      methods.push(req.method());
      if (methods.length === 1) {
        receivedMember = member;
        await page.route("**/api/account", async (account) => {
          await allowAccount.promise;
          return account.fulfill({
            json: { guest: false, user: { id: "member-b" } },
          });
        });
        first.resolve();
      }
      if (member && member !== "member-b")
        return r.fulfill({ status: 412, json: { error: "합성 세션 교체" } });
      return r.fulfill({
        headers: { "x-lv-member-checked": "1" },
        json: {
          evaluation: {
            jobId,
            contextKey: "b".repeat(64),
            status,
            items: status === "complete" ? items : criteria,
          },
        },
      });
    });
    await openPostingEvidenceHarness(page, harness, entry);
    await first.promise;
    try {
      expect(receivedMember).toBe("test-member");
      await expect.poll(() => focusChecks).toBeGreaterThan(1);
      await expect(card(page).getByRole("meter")).toHaveCount(0);
      await expect(card(page).getByRole("link")).toHaveCount(0);
      expect(methods).toEqual(["GET"]);
    } finally {
      allowAccount.resolve();
    }
    if (status === "complete")
      await expect(card(page).getByRole("meter")).toHaveCount(2);
    else
      await expect(
        card(page).getByRole("button", { name: "평가 시작" }),
      ).toBeVisible();
    expect(methods).toEqual(["GET", "GET"]);
    expect(levels).toEqual(["test-member", "member-b"]);
  });
}

test("재시도 지문이 거절되면 재조회로만 복구하고 새 지문에서 누른 평가만 접수한다", async ({
  page,
}) => {
  await setup(page);
  const firstKey = "a".repeat(64),
    nextKey = "b".repeat(64);
  const requests: [string, string | undefined][] = [];
  let changed = false;
  await page.route(endpoint, (r) => {
    const req = r.request(),
      post = req.method() === "POST";
    requests.push([req.method(), req.headers()["if-match"]]);
    if (post && !changed) {
      changed = true;
      return r.fulfill({ status: 412, json: { error: "합성 자료 교체" } });
    }
    return r.fulfill({
      headers: { "x-lv-member-checked": "1" },
      json: {
        evaluation: {
          jobId,
          contextKey: changed ? nextKey : firstKey,
          status: post ? "queued" : changed ? "absent" : "failed",
          items: criteria,
        },
      },
    });
  });
  await openPostingEvidenceHarness(page, harness, entry);
  await card(page).getByRole("button", { name: "평가 다시 시도" }).click();
  await expect(
    card(page).getByRole("button", { name: "평가 시작" }),
  ).toBeVisible();
  expect(requests).toEqual([
    ["GET", undefined],
    ["POST", '"' + firstKey + '"'],
    ["GET", undefined],
  ]);
  await card(page).getByRole("button", { name: "평가 시작" }).click();
  await expect(card(page)).toContainText("평가 대기 중");
  expect(requests.at(-1)).toEqual(["POST", '"' + nextKey + '"']);
});

test("상위 LV 요청의 세션 교체를 확인하면 상세를 읽기 전에 회원과 기준부터 복구한다", async ({
  page,
}) => {
  await setup(page);
  const reads: (string | undefined)[] = [];
  const detail: string[] = [];
  await page.route("**/api/jobs/my-levels?*", async (r) => {
    reads.push(r.request().headers()["x-lv-member"]);
    if (reads.length === 1) {
      await page.route("**/api/account", (a) =>
        a.fulfill({ json: { guest: false, user: { id: "member-b" } } }),
      );
      return r.fulfill({ status: 412, json: { error: "합성 세션 교체" } });
    }
    return r.fallback();
  });
  await page.route(endpoint, (r) => {
    detail.push(r.request().method());
    return r.fulfill({
      headers: { "x-lv-member-checked": "1" },
      json: {
        evaluation: {
          jobId,
          status: "absent",
          items: criteria,
          contextKey: "a".repeat(64),
        },
      },
    });
  });
  await openPostingEvidenceHarness(page, harness, entry);
  await expect(
    card(page).getByRole("button", { name: "평가 시작" }),
  ).toBeVisible();
  expect(reads).toEqual(["test-member", "member-b"]);
  expect(detail).toEqual(["GET"]);
});

for (const missing of ["회원 확인", "지문"] as const) {
  test(`상세 응답에 ${missing}이 없으면 확인되지 않은 접수를 보내지 않는다`, async ({
    page,
  }) => {
    await setup(page);
    const methods: string[] = [];
    await page.route(endpoint, (r) => {
      methods.push(r.request().method());
      return r.fulfill({
        headers: missing === "지문" ? { "x-lv-member-checked": "1" } : {},
        json: {
          evaluation: {
            jobId,
            status: missing === "지문" ? "absent" : "complete",
            items: missing === "지문" ? criteria : items,
          },
        },
      });
    });
    await openPostingEvidenceHarness(page, harness, entry);
    await expect(card(page)).toContainText("새로고침");
    await expect(card(page).getByRole("meter")).toHaveCount(0);
    expect(methods).toEqual(["GET"]);
  });
}

test("최초 상세 GET에서 공고 기준이 교체되면 새 기준을 읽은 뒤 평가 시작을 기다린다", async ({
  page,
}) => {
  await setup(page);
  const nextCriteria = criteria.map((item) => ({
    ...item,
    criterion: "합성 변경 기준",
  }));
  const methods: string[] = [];
  await page.route(endpoint, async (r) => {
    methods.push(r.request().method());
    if (methods.length === 1)
      await page.route("**/api/jobs/focus?*", (next) =>
        next.fulfill({ json: { items: nextCriteria } }),
      );
    return r.fulfill({
      headers: checked,
      json: {
        evaluation: {
          jobId,
          status: "absent",
          items: nextCriteria,
          contextKey,
        },
      },
    });
  });
  await openPostingEvidenceHarness(page, harness, entry);
  await expect(
    card(page).getByRole("button", { name: "평가 시작" }),
  ).toBeVisible();
  await expect(card(page).getByRole("meter")).toHaveCount(0);
  expect(methods).toEqual(["GET", "GET"]);
});

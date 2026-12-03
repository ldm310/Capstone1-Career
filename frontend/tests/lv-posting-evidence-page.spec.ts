import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import type {
  LvPostingEvidence,
  LvPostingEvidenceItem,
} from "@/types/lv-posting-evidence";
import {
  buildPostingEvidenceHarness,
  openPostingEvidenceHarness,
} from "./helpers/posting-evidence-harness";
import { fixtureJobs } from "./public-jobs-fixture";

const jobId = "be:73";
const route = "/comparison/evidence?job=be%3A73";
const entry = "/jobs?job=be%3A73&view=stats";
const endpoint = "**/api/lv-stat/posting-evidence?jobId=be%3A73";
const missingText = "현재 공고에서 원문을 확인할 수 없습니다.";
const first: LvPostingEvidenceItem = {
  id: "first",
  text: "합성 문장 <b>가</b>",
  requirements: ["필수", "우대"],
  mapped: ["Python", "Java"],
  level: 3.1,
  score: 62,
  lineScore: 51,
  rule: "name",
  ruleLabel: "지정 언어의 LV 중 가장 높은 값을 반영합니다.",
  inputs: [
    { label: "Python", lv: 3.1, selected: true },
    { label: "Java", lv: 2, selected: false },
  ],
};
const second: LvPostingEvidenceItem = {
  id: "second",
  text: "합성 문장 나",
  requirements: ["우대"],
  mapped: ["언어"],
  level: 2,
  score: 40,
  lineScore: 40,
  rule: "kind",
  ruleLabel: "연결된 종류의 LV를 반영합니다.",
  inputs: [{ label: "언어", lv: 2, selected: true }],
};
const evidence: LvPostingEvidence = {
  jobId,
  analyzedAt: "2026-01-03T00:00:00Z",
  status: "ready",
  categories: [
    {
      code: "L",
      name: "프로그래밍 언어 활용",
      score: 35,
      lines: 3,
      items: [
        first,
        second,
        {
          ...second,
          id: "removed",
          text: null,
          requirements: [],
          level: 0.1,
          score: 2,
          lineScore: 2,
          inputs: [{ label: "언어", lv: 0.1, selected: true }],
        },
      ],
    },
    {
      code: "B",
      name: "백엔드 개발",
      score: 40,
      lines: 1,
      items: [
        {
          ...first,
          level: 2,
          score: 40,
          rule: "branch",
          mapped: ["API"],
          ruleLabel: "연결된 분야의 LV를 반영합니다.",
          inputs: [{ label: "API", lv: 2, selected: true }],
        },
      ],
    },
  ],
};
const other: LvPostingEvidence = {
  jobId: "be:74",
  analyzedAt: null,
  status: "ready",
  categories: [
    {
      code: "A",
      name: "AI 기술",
      score: 0,
      lines: 1,
      items: [
        {
          id: "zero",
          text: "합성 문장 다",
          requirements: ["필수"],
          mapped: ["AI 도구"],
          level: 0,
          score: 0,
          lineScore: 0,
          rule: "ai_tool",
          ruleLabel: "검증 PR과 도구 흔적을 확인한 결과 0을 반영합니다.",
          inputs: [{ label: "도구 흔적", lv: 0, selected: true }],
        },
      ],
    },
  ],
};
let harness: Awaited<ReturnType<typeof buildPostingEvidenceHarness>>;
test.beforeAll(async () => {
  harness = await buildPostingEvidenceHarness();
});
async function read(page: Page, data = evidence) {
  await page.route(
    "**/api/lv-stat/posting-evidence?jobId=" + encodeURIComponent(data.jobId),
    (r) => r.fulfill({ json: { evidence: data } }),
  );
}
const detail = (page: Page) =>
  page.getByRole("region", { name: "선택한 요구사항" });
const tab = (page: Page, name: string) =>
  page.getByRole("tab", { name: new RegExp(name) });
const row = (page: Page, name: string) =>
  page.getByRole("button", { name: new RegExp(name) });

test("같은 문장의 카테고리 반영 점수와 전체 점수, 원문과 실제 선택값을 구별한다", async ({
  page,
}) => {
  const result = {
    ...evidence,
    categories: evidence.categories.map((category) => ({
      ...category,
      unknownLines: 17,
    })),
    debug: "관리자용 합성 진단",
  };
  await read(page, result);
  await openPostingEvidenceHarness(page, harness, route);
  await expect(
    page.getByRole("heading", { level: 1, name: "공고별 역량 근거" }),
  ).toBeVisible();
  await expect(page.getByRole("tab")).toHaveCount(2);
  await expect(tab(page, "프로그래밍 언어 활용")).toContainText("35점");
  await expect(page.getByText(/104점.*÷.*3.*35점/)).toBeVisible();
  await expect(detail(page)).toContainText("합성 문장 <b>가</b>");
  await expect(detail(page).locator("b")).toHaveCount(0);
  await expect(detail(page)).toContainText(/필수.*우대/);
  await expect(detail(page)).toContainText(/카테고리 반영 점수\s*62점/);
  await expect(detail(page)).toContainText(/문장 전체 점수\s*51점/);
  await expect(detail(page)).toContainText(first.ruleLabel);
  const inputs = detail(page).getByRole("list", { name: "내 분석값" });
  await expect(
    inputs.getByRole("listitem").filter({ hasText: "Python" }),
  ).toContainText(/LV 3.1.*선택/);
  await expect(
    inputs.getByRole("listitem").filter({ hasText: "Java" }),
  ).toContainText("LV 2");
  await expect(
    inputs.getByRole("listitem").filter({ hasText: "Java" }),
  ).not.toContainText("선택");
  await tab(page, "프로그래밍 언어 활용").press("ArrowRight");
  await expect(tab(page, "백엔드 개발")).toBeFocused();
  await expect(detail(page)).toContainText(/카테고리 반영 점수\s*40점/);
  await expect(detail(page)).toContainText(/문장 전체 점수\s*51점/);
  await tab(page, "백엔드 개발").press("Home");
  await row(page, "원문").press("Enter");
  await expect(detail(page)).toContainText(missingText);
  await expect(detail(page)).toContainText(/카테고리 반영 점수\s*2점/);
  await expect(
    page.getByRole("link", { name: "내 전체 역량 근거" }),
  ).toHaveAttribute("href", "/analysis/evidence");
  await expect(page.locator("main")).not.toContainText(/unknown|모름|관리자/);
});

test("공고가 바뀌면 새 공고의 요구사항과 0점 축만 보인다", async ({ page }) => {
  await read(page);
  await read(page, other);
  await openPostingEvidenceHarness(page, harness, route);
  await expect(detail(page)).toContainText(first.text!);
  await page.evaluate(() => {
    history.pushState(null, "", "?job=be%3A74");
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
  await expect(page.getByRole("tab")).toHaveCount(1);
  await expect(tab(page, "AI 기술")).toContainText("0점");
  await expect(detail(page)).toContainText("합성 문장 다");
  await expect(page.locator("main")).not.toContainText(first.text!);
  await expect(
    page.getByRole("link", { name: "비교 화면으로" }),
  ).toHaveAttribute("href", "/jobs?job=be%3A74&view=stats");
});

test("공고가 없는 옛 주소만 개인 경로로 보내고 잘못된 공고는 다시 선택하게 한다", async ({
  page,
}) => {
  await page.route("**/analysis/evidence", (r) =>
    r.fulfill({ body: "개인 화면" }),
  );
  await openPostingEvidenceHarness(page, harness, "/comparison/evidence");
  await expect(page).toHaveURL(/\/analysis\/evidence$/);
  for (const query of [
    "?job=",
    "?job=be%3A0",
    "?job=board%3Aexample",
    "?job=be%3A11&job=be%3A12",
    "?job=be%3A9007199254740992",
  ]) {
    await page.goto("/comparison/evidence" + query);
    await expect(
      page.getByRole("link", { name: "공고 선택하기" }),
    ).toBeVisible();
    await expect(
      page.getByRole("link", { name: "비교 화면으로" }),
    ).toHaveAttribute("href", "/comparison");
    await expect(
      page
        .locator(".feature-breadcrumb")
        .getByRole("link", { name: "역량 비교" }),
    ).toHaveAttribute("href", "/comparison");
    await expect(page.getByRole("tab")).toHaveCount(0);
  }
  await page.route("**/sign-in?*", (r) => r.fulfill({ body: "로그인" }));
  for (const [address, expected] of [
    [route, route],
    ["/comparison/evidence?job=be%3A7&job=be%3A8", "/comparison"],
    ["/comparison/evidence?job=https%3A%2F%2Foutside.invalid", "/comparison"],
    ["/comparison/evidence", "/analysis/evidence"],
  ]) {
    await openPostingEvidenceHarness(page, harness, address, false);
    await expect(page).toHaveURL(/\/sign-in\?/);
    expect(new URL(page.url()).searchParams.get("next")).toBe(expected);
  }
});

test("분석 없음, 매핑 없음, 점수 없음을 구별한다", async ({ page }) => {
  for (const [status, message] of [
    ["no_profile", /완료된.*분석/],
    ["not_mapped", /연결된 요구사항/],
    ["no_scores", /계산할 수 있는.*점수/],
  ] as const) {
    await read(page, { ...evidence, status, categories: [] });
    await openPostingEvidenceHarness(page, harness, route);
    await expect(page.getByText(message)).toBeVisible();
    await expect(page.getByRole("tab")).toHaveCount(0);
  }
});

test("401·403·404·502를 구별하고 읽기 실패 시 같은 공고를 다시 읽는다", async ({
  page,
}) => {
  let status = 401;
  await page.route(endpoint, (r) =>
    status === 200
      ? r.fulfill({ json: { evidence } })
      : r.fulfill({ status, json: { error: "내부 진단" } }),
  );
  await openPostingEvidenceHarness(page, harness, route);
  await expect(page.getByRole("link", { name: "로그인하기" })).toHaveAttribute(
    "href",
    new RegExp("next="),
  );
  for (const [code, message] of [
    [403, /이용할 수 없/],
    [404, /공고를 찾을 수 없/],
    [502, /불러오지 못/],
  ] as const) {
    status = code;
    await page.reload();
    await expect(page.getByRole("alert")).toContainText(message);
  }
  await expect(page.locator("main")).not.toContainText("내부 진단");
  status = 200;
  await page.getByRole("button", { name: "다시 시도" }).click();
  await expect(detail(page)).toContainText(first.text!);
});

test("키보드로 재시도한 뒤 같은 오류이면 버튼 초점이 돌아오고 성공하면 이동하지 않는다", async ({
  page,
}) => {
  const failure = { status: 502, json: {} };
  await page.route(endpoint, (request) => request.fulfill(failure));
  await openPostingEvidenceHarness(page, harness, route);
  const retry = page.getByRole("button", { name: "다시 시도" });
  for (const response of [failure, { status: 200, json: { evidence } }]) {
    const gate = Promise.withResolvers<void>();
    await page.route(endpoint, async (request) => {
      await gate.promise;
      await request.fulfill(response);
    });
    await retry.press("Enter");
    try {
      await expect(page.getByRole("status")).toContainText("로딩 중");
      await expect(retry).toHaveCount(0);
    } finally {
      gate.resolve();
    }
    if (response.status === 502) await expect(retry).toBeFocused();
    else {
      await expect(detail(page)).toContainText(first.text!);
      await expect(page.locator("body")).toBeFocused();
    }
  }
});

for (const [status, role, name] of [
  [200, "link", "분석 화면으로"],
  [401, "link", "로그인하기"],
  [404, "link", "공고 선택하기"],
  [502, "button", "다시 시도"],
] as const) {
  test(`같은 응답으로 창 복귀 시 ‘${name}’에 키보드 초점을 복원한다`, async ({
    page,
  }) => {
    const response = {
      status,
      json:
        status === 200
          ? { evidence: { ...evidence, status: "no_profile", categories: [] } }
          : {},
    };
    await page.route(endpoint, (request) => request.fulfill(response));
    await openPostingEvidenceHarness(page, harness, route);
    const action = page.getByRole(role, { name, exact: true });
    await action.focus();
    await expect(action).toBeFocused();
    const gate = Promise.withResolvers<void>();
    await page.route(endpoint, async (request) => {
      await gate.promise;
      await request.fulfill(response);
    });
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    try {
      await expect(page.getByRole("status")).toContainText("로딩 중");
      await expect(action).toHaveCount(0);
    } finally {
      gate.resolve();
    }
    await expect(action).toBeFocused();
  });
}

test("창 복귀 시 이전 본문을 숨기고 현재 응답의 선택과 키보드 위치를 복원한다", async ({
  page,
}) => {
  await read(page);
  await openPostingEvidenceHarness(page, harness, route);
  const selected = row(page, "합성 문장 나");
  await selected.press("Enter");
  await selected.focus();
  const gate = Promise.withResolvers<void>();
  const update = structuredClone(evidence);
  update.categories[0].items.reverse();
  update.categories[0].items[1].text = "다시 읽은 합성 문장 나";
  await page.route(endpoint, async (r) => {
    await gate.promise;
    await r.fulfill({ json: { evidence: update } });
  });
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  try {
    await expect(page.getByRole("status")).toContainText("로딩 중");
    await expect(detail(page)).toHaveCount(0);
  } finally {
    gate.resolve();
  }
  await expect(row(page, "다시 읽은 합성 문장 나")).toBeFocused();
  await expect(detail(page)).toContainText("다시 읽은 합성 문장 나");
});

test("같은 공고에서 서버 페이지의 회원이 바뀌면 이전 본문을 즉시 숨긴다", async ({
  page,
}) => {
  await read(page);
  await openPostingEvidenceHarness(page, harness, route);
  await expect(detail(page)).toContainText(first.text!);
  const gate = Promise.withResolvers<void>();
  await page.route(endpoint, async (request) => {
    await gate.promise;
    await request.fulfill({
      json: { evidence: { ...evidence, status: "no_profile", categories: [] } },
    });
  });
  await page.evaluate(() => {
    const server = (
      window as unknown as {
        postingEvidenceBoundary: { user: () => Promise<{ id: string }> };
      }
    ).postingEvidenceBoundary;
    server.user = async () => ({ id: "next-member" });
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
  try {
    await expect(page.getByRole("status")).toContainText("로딩 중");
    await expect(detail(page)).toHaveCount(0);
  } finally {
    gate.resolve();
  }
  await expect(page.getByText(/아직 완료된 GitHub 분석/)).toBeVisible();
});

test("회원 전환 이후 도착한 이전 응답이 새 회원 안내를 덮어쓰지 않는다", async ({
  page,
}) => {
  await page.addInitScript(() => {
    const parse = Response.prototype.json;
    let first = true;
    Response.prototype.json = async function () {
      const data = await parse.call(this);
      if (
        first &&
        new URL(this.url).pathname === "/api/lv-stat/posting-evidence"
      ) {
        first = false;
        await new Promise<void>((resolve) => {
          window.addEventListener("test:release", () => resolve(), {
            once: true,
          });
          document.documentElement.dataset.delayed = "true";
        });
      }
      return data;
    };
  });
  await read(page);
  await openPostingEvidenceHarness(page, harness, route);
  await expect(page.locator("html")).toHaveAttribute("data-delayed", "true");
  await page.route(endpoint, (r) => r.fulfill({ status: 401, json: {} }));
  await page.evaluate(() => window.dispatchEvent(new Event("career:account")));
  const login = page.getByRole("link", { name: "로그인하기" });
  await expect(login).toBeVisible();
  await page.evaluate(async () => {
    window.dispatchEvent(new Event("test:release"));
    await new Promise((resolve) =>
      requestAnimationFrame(() => requestAnimationFrame(resolve)),
    );
  });
  await expect(login).toBeVisible();
  await expect(detail(page)).toHaveCount(0);
});

for (const width of [1440, 390, 320]) {
  test(
    width + "px에서 요구사항 목록과 선택 상세를 읽을 수 있다",
    async ({ page }, info) => {
      await page.setViewportSize({ width, height: 900 });
      const data = structuredClone(evidence);
      data.categories[0].items[1].text = "합성".repeat(80);
      await read(page, data);
      await openPostingEvidenceHarness(page, harness, route);
      await expect(detail(page)).toBeVisible();
      await page.evaluate(() => document.fonts.ready);
      const list = await page
        .getByRole("group", { name: "반영된 요구사항" })
        .boundingBox();
      const selected = await detail(page).boundingBox();
      if (width > 760)
        expect(selected!.x).toBeGreaterThan(list!.x + list!.width);
      else expect(selected!.y).toBeGreaterThan(list!.y + list!.height);
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBeLessThanOrEqual(width);
      if (width === 390)
        expect(
          (
            await new AxeBuilder({ page })
              .include(".member-evidence")
              .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
              .analyze()
          ).violations,
        ).toEqual([]);
      await read(page);
      await page.reload();
      await expect(detail(page)).toContainText(first.text!);
      await page.evaluate(() => document.fonts.ready);
      await page.screenshot({
        path: info.outputPath("posting-evidence.png"),
        fullPage: true,
      });
    },
  );
}

type ComparisonFixture = {
  source?: "LV_STAT" | "RDS" | "NONE";
  empty?: boolean;
  simulated?: boolean;
  exampleKeywords?: boolean;
  dummyJob?: boolean;
};

async function mockComparison(page: Page, fixture: ComparisonFixture = {}) {
  await page.route("**/api/jobs?id=*", (r) => {
    const job = {
      ...fixtureJobs[0],
      id: new URL(r.request().url()).searchParams.get("id"),
      company: "합성 회사",
      title: "합성 공고",
      url: "https://example.invalid/job",
      dummy: fixture.dummyJob,
    };
    return r.fulfill({ json: { jobs: [job] } });
  });
  await page.route("**/api/jobs/keywords?*", (r) =>
    r.fulfill({
      json: {
        source: fixture.exampleKeywords ? "EXAMPLE" : "SAVED_REVIEW",
        version: "fixture",
        keywords: [{ id: "m", text: "합성 항목", categoryCodes: ["L"] }],
      },
    }),
  );
  await page.route("**/api/jobs/focus?*", (r) =>
    r.fulfill({
      json: {
        items: Array.from({ length: 6 }, (_, index) => ({
          seq: index + 1,
          focus: `합성 세부 역량 ${index + 1}`,
          criterion: "합성 기준",
        })),
      },
    }),
  );
  await page.route("**/api/career", (r) =>
    r.fulfill({ json: { workspace: { runs: [], documents: [] } } }),
  );
  await page.route("**/api/growth", (r) =>
    r.fulfill({ json: { growth: { reviews: [] } } }),
  );
  const levels = [
    {
      keywordId: "m",
      text: "합성 항목",
      categoryCodes: ["L"],
      score: 35,
      evaluationKind: "CONFIRMED",
      referenceKind: null,
      referenceScore: null,
    },
  ];
  await page.route("**/api/jobs/my-levels?*", (r) => {
    const source = fixture.source ?? "LV_STAT";
    if (source === "NONE") return r.fulfill({ status: 503, json: {} });
    return r.fulfill({
      json: {
        source,
        levels: fixture.empty ? [] : levels,
        sources: [{ kind: "GITHUB", simulated: fixture.simulated ?? false }],
        ...(source === "LV_STAT" && {
          axes: fixture.empty
            ? {}
            : {
                L: { score: 35, lines: 1 },
                B: { score: 40, lines: 1 },
                D: { score: 60, lines: 1 },
              },
        }),
      },
    });
  });
}

const evidenceLink = (page: Page) =>
  page.getByRole("link", { name: "역량 근거", exact: true });
const radarCard = (page: Page) =>
  page.locator(".posting-competency-card").filter({
    has: page.getByRole("heading", { name: "공고별 LV 비교" }),
  });

test("회원 LV 카드의 역량 근거를 열고 같은 공고의 역량 탭으로 복귀한다", async ({
  page,
}) => {
  await mockComparison(page);
  await read(page);
  await openPostingEvidenceHarness(page, harness, entry);
  const link = radarCard(page).getByRole("link", { name: "역량 근거" });
  await expect(link).toHaveAttribute("href", route);
  await link.click();
  await expect(page).toHaveURL(route);
  await expect(detail(page)).toContainText(first.text!);
  await page.getByRole("link", { name: "비교 화면으로" }).click();
  await expect(page).toHaveURL(entry);
  await expect(link).toHaveAttribute("href", route);
  await page.evaluate(() => {
    history.pushState(null, "", "?job=be%3A74&view=stats");
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
  await expect(link).toHaveAttribute(
    "href",
    "/comparison/evidence?job=be%3A74",
  );
  await expect(evidenceLink(page)).toHaveCount(1);
});

test("작업공간 조회가 실패해도 회원 LV 카드에서 해당 공고의 근거를 연다", async ({
  page,
}) => {
  await mockComparison(page);
  await page.route("**/api/career", (r) =>
    r.fulfill({ status: 503, json: {} }),
  );
  await read(page);
  await openPostingEvidenceHarness(page, harness, entry);
  await expect(page.getByRole("alert")).toContainText(
    "내 분석 자료를 불러오지 못했습니다.",
  );
  const link = radarCard(page).getByRole("link", { name: "역량 근거" });
  await expect(link).toHaveAttribute("href", route);
  await link.click();
  await expect(page).toHaveURL(route);
  await expect(detail(page)).toContainText(first.text!);
});

test("축이 비어도 키보드로 현재 공고의 빈 근거 화면을 연다", async ({
  page,
}) => {
  await mockComparison(page, { empty: true });
  await read(page, { ...evidence, status: "no_scores", categories: [] });
  await openPostingEvidenceHarness(page, harness, entry);
  await expect(page.getByText(/현재 표시할 카테고리/)).toBeVisible();
  const link = evidenceLink(page);
  await expect(link).toHaveAttribute("href", route);
  await link.focus();
  await expect(link).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(route);
  await expect(page.getByText(/계산할 수 있는.*점수/)).toBeVisible();
});

for (const width of [1440, 375]) {
  test(`${width}px에서 역량 근거가 LV 카드 오른쪽 맨 아래에 있다`, async ({
    page,
  }, info) => {
    await page.setViewportSize({ width, height: 900 });
    await mockComparison(page);
    await openPostingEvidenceHarness(page, harness, entry);
    const card = radarCard(page);
    const link = evidenceLink(page);
    const details = page.getByRole("region", { name: "공고별 세부 역량" });
    await expect(card.getByRole("link", { name: "역량 근거" })).toBeVisible();
    await expect(details.getByRole("link")).toHaveCount(0);
    await page.evaluate(() => document.fonts.ready);
    const left = (await card.boundingBox())!;
    const button = (await link.boundingBox())!;
    const right = (await details.boundingBox())!;
    for (const gap of [
      left.x + left.width - (button.x + button.width),
      left.y + left.height - (button.y + button.height),
    ]) {
      expect(gap).toBeGreaterThan(0);
      expect(gap).toBeLessThanOrEqual(32);
    }
    if (width > 760) expect(right.x).toBeGreaterThan(left.x + left.width);
    else expect(right.y).toBeGreaterThan(left.y + left.height);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
    await card.evaluate((element) =>
      element.scrollIntoView({ block: "start" }),
    );
    await page.screenshot({
      path: info.outputPath("posting-evidence-link.png"),
    });
  });
}

for (const [name, fixture, address, member, ready] of [
  ["RDS", { source: "RDS" }, entry, true, "공고별 LV 비교"],
  ["시뮬레이션", { simulated: true }, entry, true, "공고별 LV 비교"],
  ["예시 키워드", { exampleKeywords: true }, entry, true, "공고별 LV 비교"],
  ["예시 공고", { dummyJob: true }, entry, true, "공고별 LV 비교"],
  ["데모 모드", {}, entry + "&demo=1", true, "공고별 LV 비교"],
  [
    "유효하지 않은 공고",
    {},
    "/jobs?job=be%3A0&view=stats",
    true,
    "공고별 LV 비교",
  ],
  ["자료 미등록", { source: "NONE" }, entry, true, "분석 자료 미등록"],
  ["비회원", {}, entry, false, "개인 역량 분석"],
  ["체험", {}, "/experience?view=stats", false, "기본 역량"],
] as const) {
  test(`${name} 화면에는 공고별 역량 근거 링크가 없다`, async ({ page }) => {
    await mockComparison(page, fixture);
    await openPostingEvidenceHarness(page, harness, address, member);
    await expect(
      page.getByRole("heading", { name: ready, exact: true }),
    ).toBeVisible();
    await expect(evidenceLink(page)).toHaveCount(0);
  });
}

import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import type {
  LvEvidenceCategory,
  LvEvidenceItem,
  LvMemberEvidence,
} from "@/types/lv-evidence";
import { fixtureJobs } from "./public-jobs-fixture";
import {
  buildEvidenceHarness,
  openEvidenceHarness,
} from "./helpers/member-evidence-harness";

const jobId = "be:73";
const route = "/comparison/evidence?job=be%3A73";
const entry = "/jobs?job=be%3A73&view=stats";
const repository = (name: string, value: number) => ({
  name,
  value,
  unit: "회",
  href: "https://github.com/" + name,
});
const item = (
  id: string,
  label: string,
  value: number | null,
  level: number | null,
  unit: string,
  rest: Partial<LvEvidenceItem> = {},
): LvEvidenceItem => ({
  id,
  label,
  value,
  level,
  unit,
  included: level !== null,
  explanation: "저장된 측정값으로 단계를 정합니다.",
  sourceNote: "저장소별 상세 내역을 보관하지 않은 분석입니다.",
  sources: [],
  details: [],
  ...rest,
});
const commits = item("commits", "커밋 수", 120, 3, "회", {
  thresholds: [1, 7, 30, 180, 365],
  explanation: "분석에 반영된 내 커밋을 확인하세요.",
  sourceNote: "저장소별 커밋 수를 더한 값입니다.",
  sources: [
    repository("fixture-org/sample-api", 70),
    repository("fixture-org/sample-web", 50),
  ],
});
const lines = item("lines", "변경 줄 수", 8000, 4, "줄");
const days = item("period", "활동 기간", 90, 3, "일");
const score = item("login", "로그인·보안", 2.5, null, "점", {
  included: true,
  details: [
    { label: "득점 / 만점", value: "3 / 5점" },
    { label: "점수 상한", value: "2.5점" },
  ],
  checks: [
    {
      label: "로그인 처리",
      points: 1,
      repositories: [
        {
          name: "fixture-org/check",
          href: "https://github.com/fixture-org/check",
        },
      ],
    },
  ],
});
const category = (
  code: LvEvidenceCategory["code"],
  name: string,
  lv: number | null,
  items: LvEvidenceItem[],
): LvEvidenceCategory => ({
  code,
  name,
  lv,
  status: lv === null ? "unavailable" : "available",
  summary: "분석에 저장된 카테고리 LV입니다.",
  items,
});
const evidence: LvMemberEvidence = {
  analyzedAt: "2026-11-30T01:00:00Z",
  repositoriesAnalyzed: 2,
  categories: [
    {
      ...category("L", "프로그래밍 활용", 3.3, []),
      bestLanguage: "Python",
      languages: [
        {
          name: "C++",
          lv: 1,
          items: [item("commits", "커밋 수", 4, 1, "회")],
          summary: "저장된 C++ 평균입니다.",
        },
        {
          name: "Python",
          lv: 3.3,
          items: [commits, lines, days],
          summary: "언어별 커밋 수, 변경 줄 수, 활동 기간의 단계 평균입니다.",
        },
      ],
    },
    category("O", "운영 배포", 0, [
      item("deploy", "배포 저장소 수", 0, 0, "개"),
    ]),
    category("B", "백엔드 개발", 2.5, [score]),
    category("E", "데이터 엔지니어", 0.7, [item("dags", "DAG 수", 1, 1, "개")]),
    category("D", "데이터베이스", 1.5, [
      item("table", "설계 테이블 수", 3, 2, "개"),
    ]),
    category("F", "프론트엔드 앱", null, [
      item("api", "API 연동", null, null, "개"),
    ]),
    category("A", "AI 기술", 4, [item("techniques", "AI 기법", 10, 4, "개")]),
  ],
};
let harness: Awaited<ReturnType<typeof buildEvidenceHarness>>;
test.beforeAll(async () => {
  harness = await buildEvidenceHarness();
});
async function read(page: Page, data: LvMemberEvidence | null = evidence) {
  await page.route("**/api/lv-stat/evidence", (route) =>
    route.fulfill({ json: { evidence: data } }),
  );
}
const metric = (page: Page, name: string) =>
  page.getByRole("button", { name: new RegExp(name) });
const active = (page: Page, name: string) =>
  page.getByRole("tab", { name, selected: true });

test("일곱 탭의 개인 LV, 최고 언어와 선택 항목의 측정값을 전환한다", async ({
  page,
}) => {
  await read(page);
  await openEvidenceHarness(page, harness, route);
  await expect(
    page.getByRole("heading", { level: 1, name: "역량 근거" }),
  ).toBeVisible();
  await expect(active(page, "프로그래밍 활용")).toHaveCount(1);
  await expect(page.getByRole("tab")).toHaveText([
    "프로그래밍 활용",
    "운영 배포",
    "백엔드 개발",
    "데이터 엔지니어",
    "데이터베이스",
    "프론트엔드 앱",
    "AI 기술",
  ]);
  await expect(page.getByText("내 카테고리 LV · 5점 기준")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Python LV 3.3" }),
  ).toBeVisible();
  await expect(metric(page, "커밋 수")).toHaveAttribute("aria-pressed", "true");
  await expect(
    page.getByRole("link", { name: "fixture-org/sample-api" }),
  ).toHaveAttribute("href", "https://github.com/fixture-org/sample-api");
  await expect(page.getByText("365회", { exact: true })).toBeVisible();
  await metric(page, "변경 줄 수").focus();
  await page.keyboard.press("Enter");
  await expect(metric(page, "변경 줄 수")).toContainText("8,000줄");
  await expect(
    page.getByRole("heading", { name: "변경 줄 수 근거" }),
  ).toBeVisible();
  await expect(page.getByText(lines.sourceNote)).toBeVisible();
  await expect(
    page.getByRole("link", { name: "fixture-org/sample-api" }),
  ).toHaveCount(0);
  await page.getByRole("combobox", { name: "언어" }).selectOption("C++");
  await expect(page.getByRole("heading", { name: "C++ LV 1.0" })).toBeVisible();
  await expect(metric(page, "커밋 수")).toContainText("4회");
  await active(page, "프로그래밍 활용").focus();
  await page.keyboard.press("ArrowRight");
  await expect(active(page, "운영 배포")).toBeFocused();
  await expect(
    page.getByRole("heading", { name: "운영 배포 LV 0.0" }),
  ).toBeVisible();
  await expect(metric(page, "배포 저장소 수")).toContainText("0개");
  for (const [tab, lv, first] of [
    ["백엔드 개발", "2.5", "로그인·보안"],
    ["데이터 엔지니어", "0.7", "DAG 수"],
    ["데이터베이스", "1.5", "설계 테이블 수"],
    ["프론트엔드 앱", "미산정", "API 연동"],
    ["AI 기술", "4.0", "AI 기법"],
  ]) {
    await page.getByRole("tab", { name: tab }).click();
    await expect(
      page.getByRole("heading", { name: new RegExp(tab + ".*" + lv) }),
    ).toBeVisible();
    await expect(metric(page, first)).toHaveAttribute("aria-pressed", "true");
    if (tab === "백엔드 개발") {
      await expect(metric(page, first)).toContainText("2.5점");
      await expect(metric(page, first)).not.toContainText("단계");
      await expect(page.getByText("점수 상한")).toBeVisible();
      await expect(
        page.getByRole("link", { name: "fixture-org/check" }),
      ).toHaveAttribute("href", "https://github.com/fixture-org/check");
    }
    if (tab === "프론트엔드 앱")
      await expect(metric(page, first)).not.toContainText("0개");
  }
  await active(page, "AI 기술").press("Home");
  await expect(active(page, "프로그래밍 활용")).toBeFocused();
  await expect(page.getByText(/분석한 저장소 2개/)).toBeVisible();
});

test("로딩과 오류 재시도, 분석 없음과 이전 분석의 미보관 내역을 구별한다", async ({
  page,
}) => {
  let release!: () => void;
  const wait = new Promise<void>((resolve) => {
    release = resolve;
  });
  let attempts = 0;
  await page.route("**/api/lv-stat/evidence", async (route) => {
    if (++attempts === 1) {
      await wait;
      await route.fulfill({ status: 502, json: { error: "internal text" } });
    } else await route.fulfill({ json: { evidence: null } });
  });
  await openEvidenceHarness(page, harness, route);
  await expect(page.getByRole("status")).toContainText("로딩 중");
  release();
  await expect(page.getByRole("alert")).toContainText("불러오지 못");
  await page.getByRole("button", { name: "다시 시도" }).click();
  await expect(page.getByRole("link", { name: /분석 화면/ })).toHaveAttribute(
    "href",
    "/analysis",
  );
  await expect(page.getByRole("tab")).toHaveCount(0);
  await read(page, {
    ...evidence,
    analyzedAt: "",
    categories: [category("L", "프로그래밍 활용", 2, [])],
  });
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "프로그래밍 활용 LV 2.0" }),
  ).toBeVisible();
  await expect(page.getByText(/세부 항목.*보관/)).toBeVisible();
  await expect(page.getByText("분석일 정보 없음")).toBeVisible();
});

const nextMemberEvidence: LvMemberEvidence = {
  ...evidence,
  categories: [category("O", "운영 배포", 2.5, [])],
};

test("출처에서 창으로 돌아오면 재확인한 언어·항목과 키보드 위치를 복원한다", async ({
  page,
}) => {
  const first = structuredClone(evidence);
  const alternate = first.categories[0].languages![0];
  alternate.items.push({
    ...lines,
    sources: [repository("fixture-org/cpp-src", 8)],
  });
  await read(page, first);
  await openEvidenceHarness(page, harness, route);
  await page.getByRole("combobox", { name: "언어" }).selectOption("C++");
  await metric(page, "변경 줄 수").press("Enter");
  const link = page.getByRole("link", { name: "fixture-org/cpp-src" });
  await link.focus();
  const popup = page.waitForEvent("popup");
  await link.press("Enter");
  const sourcePage = await popup;
  const gate = Promise.withResolvers<void>();
  const current = structuredClone(first);
  current.categories[0].languages![0].items[1].value = 81;
  await page.route("**/api/lv-stat/evidence", async (request) => {
    await gate.promise;
    await request.fulfill({ json: { evidence: current } });
  });
  await sourcePage.close();
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  try {
    await expect(page.getByRole("status")).toContainText("로딩 중");
    await expect(link).toHaveCount(0);
  } finally {
    gate.resolve();
  }
  await expect(page.getByRole("combobox", { name: "언어" })).toHaveValue("C++");
  await expect(metric(page, "변경 줄 수")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(metric(page, "변경 줄 수")).toContainText("81줄");
  await expect(link).toBeFocused();
});

test("창 복귀 후 새 자료에 선택한 항목이나 출처가 없으면 새 항목으로 이동한다", async ({
  page,
}) => {
  const previous = structuredClone(evidence);
  previous.categories[2].items.unshift(item("gate", "게이트", 1, null, "개"));
  await read(page, previous);
  await openEvidenceHarness(page, harness, route);
  await page.getByRole("tab", { name: "백엔드 개발" }).click();
  await metric(page, "로그인·보안").press("Enter");
  const oldLink = page.getByRole("link", { name: "fixture-org/check" });
  await oldLink.focus();
  const current = structuredClone(previous);
  current.categories[2].items.pop();
  await read(page, current);
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(metric(page, "게이트")).toBeFocused();
  await expect(
    page.getByRole("heading", { name: "게이트 근거" }),
  ).toBeVisible();
  await expect(oldLink).toHaveCount(0);
});

test("창 복귀 때 기본 언어나 항목 순서가 바뀌어도 읽던 유효한 항목을 유지한다", async ({
  page,
}) => {
  await read(page);
  await openEvidenceHarness(page, harness, route);
  const link = page.getByRole("link", { name: "fixture-org/sample-web" });
  await link.focus();
  const current = structuredClone(evidence);
  current.categories[0].lv = 4;
  current.categories[0].bestLanguage = "C++";
  current.categories[0].languages![0].lv = 4;
  current.categories[0].languages![1].items.reverse();
  await read(page, current);
  const refreshed = page.waitForResponse("**/api/lv-stat/evidence");
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await refreshed;
  await expect(link).toBeFocused();
  await expect(page.getByRole("combobox")).toHaveValue("Python");
  await expect(metric(page, "커밋 수")).toHaveAttribute("aria-pressed", "true");
});

for (const event of ["focus", "career:account"] as const) {
  test(`회원 전환 시 ${event}에서 이전 근거를 숨기고 현재 세션을 다시 읽는다`, async ({
    page,
  }) => {
    await read(page);
    await openEvidenceHarness(page, harness, route);
    const oldRepo = page.getByRole("link", { name: "fixture-org/sample-api" });
    await expect(oldRepo).toBeVisible();

    const gate = Promise.withResolvers<void>();
    await page.route("**/api/lv-stat/evidence", async (request) => {
      await gate.promise;
      await request.fulfill(
        event === "focus"
          ? { json: { evidence: nextMemberEvidence } }
          : { status: 401, json: { error: "로그인이 필요합니다." } },
      );
    });
    await page.evaluate(
      (event) => window.dispatchEvent(new Event(event)),
      event,
    );
    try {
      await expect(oldRepo).toHaveCount(0);
      await expect(page.getByRole("status")).toContainText("로딩 중");
    } finally {
      gate.resolve();
    }
    if (event === "focus")
      await expect(
        page.getByRole("heading", { name: "운영 배포 LV 2.5" }),
      ).toBeVisible();
    else await expect(page.getByRole("alert")).toBeVisible();
    await expect(oldRepo).toHaveCount(0);
  });
}

test("회원 전환 뒤에 끝난 이전 세션의 본문 읽기는 새 근거를 덮어쓰지 않는다", async ({
  page,
}) => {
  // HTTP가 끝나도 비동기 본문 처리가 늦게 반환될 수 있다. 첫 근거의 해석만 보류한다.
  await page.addInitScript(() => {
    const parse = Response.prototype.json;
    let first = true;
    Response.prototype.json = async function () {
      const data = await parse.call(this);
      if (first && new URL(this.url).pathname === "/api/lv-stat/evidence") {
        first = false;
        await new Promise<void>((resolve) => {
          window.addEventListener("test:release-evidence", () => resolve(), {
            once: true,
          });
          document.documentElement.dataset.waitingForFirstEvidence = "true";
        });
      }
      return data;
    };
  });
  await read(page);
  await openEvidenceHarness(page, harness, route);
  await expect(page.locator("html")).toHaveAttribute(
    "data-waiting-for-first-evidence",
    "true",
  );
  await read(page, nextMemberEvidence);
  await page.evaluate(() => window.dispatchEvent(new Event("career:account")));
  const current = page.getByRole("heading", { name: "운영 배포 LV 2.5" });
  await expect(current).toBeVisible();
  await page.evaluate(async () => {
    window.dispatchEvent(new Event("test:release-evidence"));
    await new Promise((resolve) =>
      requestAnimationFrame(() => requestAnimationFrame(resolve)),
    );
  });
  await expect(current).toBeVisible();
  await expect(
    page.getByRole("link", { name: "fixture-org/sample-api" }),
  ).toHaveCount(0);
});

test("공고 복귀 경로와 로그인 후 이동을 안전하게 보존한다", async ({
  page,
}) => {
  await read(page);
  await openEvidenceHarness(page, harness, route);
  const back = page.getByRole("link", { name: "비교 화면으로" });
  await expect(back).toHaveAttribute("href", entry);
  for (const bad of [
    "?job=https://elsewhere.invalid",
    "?job=be%3A0",
    "?job=be",
    "?job=dummy",
    "?job=be%3A4&job=be%3A7",
    "?returnUrl=//elsewhere.invalid",
    "",
  ]) {
    await page.goto("/comparison/evidence" + bad);
    await expect(back).toHaveAttribute("href", "/comparison");
  }
  for (const valid of ["dummy:sample-role", "board:synthetic-key"]) {
    const query = new URLSearchParams({ job: valid });
    await page.goto("/comparison/evidence?" + query);
    await expect(back).toHaveAttribute(
      "href",
      "/jobs?" + query + "&view=stats",
    );
  }
  await page.route("**/sign-in?*", (route) => route.fulfill({ body: "login" }));
  await openEvidenceHarness(page, harness, route, false);
  await expect(page).toHaveURL(/\/sign-in\?/);
  expect(new URL(page.url()).searchParams.get("next")).toBe(route);
});

for (const width of [1440, 390, 320]) {
  test(
    width + "px에서 출처·긴 이름·단계 기준이 화면에 맞고 선택 구역이 구분된다",
    async ({ page }, info) => {
      await page.setViewportSize({ width, height: 900 });
      const data = structuredClone(evidence);
      const activeItem = data.categories[0].languages![1].items[0];
      const long = "fixture-org/" + "long-repository-".repeat(5) + "fixture";
      activeItem.sources.push(repository(long, 1), {
        ...repository("fixture-org/unsafe", 1),
        href: "https://github.com.evil.invalid/fixture-org/unsafe",
      });
      await read(page, data);
      await openEvidenceHarness(page, harness, route);
      const link = page.getByRole("link", { name: long });
      await expect(link).toBeVisible();
      await expect(
        page.getByRole("link", { name: "fixture-org/unsafe" }),
      ).toHaveCount(0);
      const box = await metric(page, "커밋 수").boundingBox(),
        detail = await page
          .getByRole("heading", { name: "커밋 수 근거" })
          .boundingBox();
      if (width > 800) expect(detail!.x).toBeGreaterThan(box!.x + box!.width);
      else expect(detail!.y).toBeGreaterThan(box!.y + box!.height);
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBeLessThanOrEqual(width);
      await page.getByRole("tab", { name: "AI 기술" }).click();
      await expect(active(page, "AI 기술")).toBeVisible();
      await read(page);
      await page.reload();
      await expect(
        page.getByRole("heading", { name: "커밋 수 근거" }),
      ).toBeVisible();
      await page.evaluate(() => document.fonts.ready);
      if (width === 390) {
        const audit = await new AxeBuilder({ page })
          .include(".member-evidence")
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze();
        expect(audit.violations).toEqual([]);
      }
      if (width !== 320)
        await page.screenshot({
          path: info.outputPath("evidence.png"),
          fullPage: true,
        });
    },
  );
}

test("회원 분석 레이더와 빈 축에서 진입하고 같은 공고 탭으로 복귀한다", async ({
  page,
}) => {
  await read(page);
  const job = { ...fixtureJobs[0], id: jobId };
  await page.route("**/api/jobs?id=*", (route) =>
    route.fulfill({ json: { jobs: [job] } }),
  );
  await page.route("**/api/jobs/keywords?*", (route) =>
    route.fulfill({
      json: {
        source: "SAVED_REVIEW",
        version: "fixture",
        keywords: [{ id: "m", text: "합성 항목", categoryCodes: ["L"] }],
      },
    }),
  );
  await page.route("**/api/career", (route) =>
    route.fulfill({ json: { workspace: { runs: [], documents: [] } } }),
  );
  await page.route("**/api/growth", (route) =>
    route.fulfill({ json: { growth: { reviews: [] } } }),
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
  let source = "LV_STAT",
    empty = false,
    simulated = false;
  await page.route("**/api/jobs/my-levels?*", (route) =>
    route.fulfill({
      json: {
        source,
        levels: empty ? [] : levels,
        sources: [{ kind: "GITHUB", simulated }],
        ...(source === "LV_STAT"
          ? { axes: empty ? {} : { L: { score: 35, lines: 1 } } }
          : {}),
      },
    }),
  );
  await openEvidenceHarness(page, harness, entry);
  const link = page.getByRole("link", { name: "역량 근거", exact: true });
  await expect(link).toHaveAttribute("href", route);
  await link.click();
  await expect(
    page.getByRole("heading", { name: "Python LV 3.3" }),
  ).toBeVisible();
  empty = true;
  await page.getByRole("link", { name: "비교 화면으로" }).click();
  await expect(page).toHaveURL(new RegExp("/jobs\\?job=be%3A73&view=stats$"));
  await expect(page.getByText(/현재 표시할 카테고리/)).toBeVisible();
  await expect(link).toHaveAttribute("href", route);
  source = "RDS";
  empty = false;
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "공고별 LV 비교" }),
  ).toBeVisible();
  await expect(link).toHaveCount(0);
  source = "LV_STAT";
  simulated = true;
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "공고별 LV 비교" }),
  ).toBeVisible();
  await expect(link).toHaveCount(0);
  await openEvidenceHarness(page, harness, entry, false);
  await expect(
    page.getByRole("link", { name: "로그인, 회원가입" }),
  ).toBeVisible();
  await expect(link).toHaveCount(0);
  await page.goto("/experience?view=stats");
  await expect(
    page.getByRole("region", { name: "역량 분석 예시" }),
  ).toBeVisible();
  await expect(link).toHaveCount(0);
});

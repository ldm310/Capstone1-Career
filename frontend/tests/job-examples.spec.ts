import { test, expect } from "@playwright/test";
import { fixtureJobs, mockPublicJobs } from "./public-jobs-fixture";
import { jobExperience, sortPublicJobs } from "../lib/job-filters";

test("public listings stay separate from the comparison tutorial", async ({
  page,
}) => {
  await mockPublicJobs(page);
  await page.goto("/jobs");
  await expect(page.locator(".public-job-card")).toHaveCount(7);
  await expect(page.locator(".qualification-summary")).toHaveCount(0);
  await page
    .getByRole("navigation", { name: "주 메뉴" })
    .getByRole("link", { name: "역량 비교", exact: true })
    .click();
  await expect(page).toHaveURL(/\/comparison$/);
  await expect(page.getByTestId("saved-level-radar")).toHaveCount(0);
  await page.getByRole("button", { name: "역량 비교 해보기" }).click();
  await expect(page.getByTestId("saved-level-radar")).toBeVisible();
  await page.goto("/jobs?demo=low");
  await expect(page.locator(".public-job-card")).toHaveCount(7);
  await expect(page.locator(".qualification-summary")).toHaveCount(0);
  await expect(
    page.getByRole("option", { name: "인기순", exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("option", { name: "추천순", exact: true }),
  ).toHaveCount(0);
});

test("recruitment multi-select and closing order filter the public catalog with reset", async ({
  page,
}) => {
  await mockPublicJobs(page, [
    {
      ...fixtureJobs[0],
      experience: ["entry"],
      location: "판교",
      closesAt: "2099-09-29",
    },
    { ...fixtureJobs[1], experience: ["intern"], closesAt: "2099-09-28" },
    { ...fixtureJobs[6], experience: ["experienced"], closesAt: "2099-09-27" },
  ]);
  await page.goto("/jobs");
  await page.locator("summary").filter({ hasText: "채용구분" }).click();
  await page.getByLabel("신입", { exact: true }).check();
  await expect(page.locator(".public-job-card")).toHaveCount(1);
  await page.getByLabel("인턴", { exact: true }).check();
  await expect(page.locator(".public-job-card")).toHaveCount(2);
  await page.getByRole("button", { name: "필터 초기화", exact: true }).click();
  await expect(page.locator(".public-job-card")).toHaveCount(3);
  await page.getByLabel("공고 정렬").selectOption("closing");
  await expect(page.locator(".public-job-card h3").first()).toHaveText(
    fixtureJobs[6].title,
  );
  await page.locator("summary").filter({ hasText: "상세조건" }).click();
  await page.getByLabel("지역 검색").fill("판교");
  await expect(page.locator(".public-job-card")).toHaveCount(1);
});

test("job detail uses category stats tabs and preserves the original posting", async ({
  page,
}) => {
  await page.goto("/jobs?job=study-demo-backend&demo=low");
  await expect(
    page.getByRole("tablist", { name: "공고 상세 메뉴" }).getByRole("tab"),
  ).toHaveText(["공고 내용", "역량 분석"]);
  await expect(page.locator(".job-public-content")).toBeVisible();
  await expect(page.locator(".applicant-stats")).toHaveCount(0);
  await expect(page.locator(".job-posting-section h3")).toHaveText([
    "주요 업무",
    "자격요건",
    "우대사항",
    "근무 조건",
  ]);
});

test("unknown employment and deadlines are not fabricated", () => {
  expect(jobExperience({ title: "AI Engineer", employment: "정규직" })).toEqual(
    [],
  );
  expect(
    jobExperience({ title: "신입/경력 개발자", employment: "정규직" }),
  ).toEqual(["any", "entry", "experienced"]);
  const base = { postedAt: null, company: "테스트" };
  expect(
    sortPublicJobs(
      [
        { ...base, id: "unknown" },
        { ...base, id: "later", closesAt: "2026-10-20T00:00:00Z" },
        { ...base, id: "sooner", closesAt: "2026-10-10T00:00:00Z" },
      ],
      "closing",
    ).map((j) => j.id),
  ).toEqual(["sooner", "later", "unknown"]);
});

test("dummy detail opens stats first and condition info separately", async ({
  page,
}) => {
  await page.goto("/jobs?job=dummy%3Abackend-platform");
  await expect(page.locator(".job-public-content")).toBeVisible();
  await expect(page.locator(".job-posting-section h3").first()).toHaveText(
    "회사 소개",
  );
  await expect(page.locator(".job-original-link")).toHaveCount(0);
  await page.getByRole("tab", { name: "역량 분석", exact: true }).click();
  await expect(page.locator(".personal-job-comparison")).toBeVisible();
  await expect(page.locator(".job-public-content")).toBeHidden();
  await expect(page.locator(".category-radar")).toHaveCount(0);
});

test("detail omits lower bars and the catalog describes the requirements view", async ({
  page,
}) => {
  await page.goto("/jobs?job=dummy%3Abackend-platform");
  await expect(page.locator(".job-public-content")).toBeVisible();
  await expect(
    page.locator(".passed-preferred, .applicant-stats, [role=progressbar]"),
  ).toHaveCount(0);
  await mockPublicJobs(page);
  await page.goto("/jobs");
  await expect(
    page.locator(".public-job-card .passed-gap").first(),
  ).toContainText("공고의 역량 요건을 확인해요");
});

test("detail removes original lookup links and unavailable-source messages", async ({
  page,
}) => {
  await page.goto("/jobs?job=dummy%3Adata-engineer");
  await expect(
    page.locator(".job-original-link, .original-missing"),
  ).toHaveCount(0);
  await page.route("**/api/jobs?**", (route) =>
    route.fulfill({
      json: {
        jobs: [
          {
            id: "no-link",
            company: "테스트",
            title: "링크 없는 공고",
            category: "backend",
            location: "서울",
            employment: "정규직",
            workplace: null,
            postedAt: null,
            url: "",
          },
        ],
        total: 1,
        nextOffset: null,
        checkedAt: new Date().toISOString(),
        unavailableSources: [],
      },
    }),
  );
  await page.goto("/jobs?job=no-link");
  await expect(
    page.locator(".job-original-link, .original-missing"),
  ).toHaveCount(0);
});

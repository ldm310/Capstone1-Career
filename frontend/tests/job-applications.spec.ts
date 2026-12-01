import { expect, test } from "@playwright/test";

test("applying stays on the posting, survives reload, and appears under applied jobs", async ({
  page,
}) => {
  const job = {
    id: "be:42",
    title: "백엔드 서비스 개발",
    company: "테스트 기업",
    category: "backend",
    employment: "정규직",
    location: "서울",
    workplace: null,
    postedAt: null,
    closesAt: null,
    url: "https://example.com/apply",
  };
  let applied = false;
  let requests = 0;
  await page.route("**/api/jobs?id=**", (route) =>
    route.fulfill({ json: { jobs: [job] } }),
  );
  await page.route("**/api/saved-jobs", (route) =>
    route.fulfill({ json: { jobs: [] } }),
  );
  await page.route("**/api/account", (route) =>
    route.fulfill({
      json: { user: { id: "member", name: "회원" }, guest: false },
    }),
  );
  await page.route("**/api/job-applications**", (route) => {
    if (route.request().method() === "POST") {
      requests++;
      expect(route.request().postDataJSON()).toEqual({ jobId: job.id });
      applied = true;
    }
    return route.fulfill({
      json:
        new URL(route.request().url()).searchParams.has("jobId") ||
        route.request().method() === "POST"
          ? { applied }
          : {
              jobs: applied
                ? [
                    {
                      ...job,
                      appliedAt: "2026-12-02T04:00:00.000Z",
                      closed: false,
                      available: true,
                    },
                  ]
                : [],
            },
    });
  });
  await page.goto("/jobs?job=be%3A42");
  await page.getByRole("button", { name: "지원하기" }).click();
  await expect(page.getByRole("button", { name: "지원 완료" })).toBeDisabled();
  await expect(page).toHaveURL(/\/jobs\?job=be%3A42$/);
  await page.reload();
  await expect(page.getByRole("button", { name: "지원 완료" })).toBeDisabled();
  expect(requests).toBe(1);
  await page.goto("/my-page?tab=applied");
  await expect(page.getByRole("link", { name: job.title })).toHaveAttribute(
    "href",
    "/jobs?job=be%3A42",
  );
});

test("a closed posting cannot be marked as applied", async ({ page }) => {
  await page.route("**/api/jobs?id=**", (route) =>
    route.fulfill({
      json: {
        jobs: [
          {
            id: "be:42",
            title: "마감 공고",
            company: "테스트 기업",
            category: "backend",
            employment: "정규직",
            location: "서울",
            workplace: null,
            postedAt: null,
            closesAt: "2020-01-01T00:00:00Z",
            url: "",
          },
        ],
      },
    }),
  );
  await page.route("**/api/job-applications**", (route) =>
    route.fulfill({ json: { applied: false } }),
  );
  await page.goto("/jobs?job=be%3A42");
  await expect(
    page.getByRole("button", { name: "마감", exact: true }),
  ).toBeDisabled();
});

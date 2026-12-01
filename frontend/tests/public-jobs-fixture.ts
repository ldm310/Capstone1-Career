import type { Page } from "@playwright/test";
import { jobExperience, sortPublicJobs } from "../lib/job-filters";
import type { PublicJob } from "../types/public-job";
export const fixtureJobs: PublicJob[] = Array.from({ length: 7 }, (_, i) => ({
  id: `fixture-${i}`,
  company: i % 2 ? "채널코퍼레이션" : "매치그룹",
  title: `${i === 6 ? "Data" : "Backend"} Engineer ${i + 1}`,
  category: i === 6 ? "data" : "backend",
  location: "서울",
  employment: "정규직",
  workplace: "하이브리드 근무",
  postedAt: `2026-09-${25 - i}T00:00:00.000Z`,
  url: `https://jobs.lever.co/zoyi/fixture-${i}`,
}));
export async function mockPublicJobs(page: Page, fixtures = fixtureJobs) {
  await page.route("**/api/jobs?**", async (route) => {
    const p = new URL(route.request().url()).searchParams;
    const offset = Number(p.get("offset")),
      limit = Number(p.get("limit") ?? fixtures.length),
      role = p.get("role"),
      id = p.get("id");
    const experience = (p.get("experience") || "").split(",").filter(Boolean);
    const matching = fixtures.filter((job) =>
      id
        ? job.id === id
        : (role === "all" || job.category === role) &&
          (!experience.length ||
            jobExperience(job).some((kind) => experience.includes(kind))) &&
          `${job.company} ${job.title} ${(job.skills || []).join(" ")}`
            .toLowerCase()
            .includes((p.get("q") || "").trim().toLowerCase()) &&
          job.location
            .toLowerCase()
            .includes((p.get("location") || "").toLowerCase()),
    );
    const jobs = sortPublicJobs(matching, p.get("sort") || "newest");
    await route.fulfill({
      json: {
        jobs: jobs.slice(offset, offset + limit),
        total: jobs.length,
        nextOffset: offset + limit < jobs.length ? offset + limit : null,
        checkedAt: "2026-09-25T10:00:00.000Z",
        unavailableSources: [],
      },
    });
  });
}

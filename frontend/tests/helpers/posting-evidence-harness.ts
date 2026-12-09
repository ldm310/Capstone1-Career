import path from "node:path";
import { fixtureJobs } from "../public-jobs-fixture";
import type { Page } from "@playwright/test";
import {
  buildFeatureHarness,
  type ExtractionHarness,
} from "./extraction-review-harness";

export function buildPostingEvidenceHarness(strict = false) {
  return buildFeatureHarness(
    `import React from "react";
    import {createRoot} from "react-dom/client";
    import {FeatureShell} from "@/components/layout/feature-shell";
    import EvidencePage from "@/app/(features)/comparison/evidence/page";
    import DetailPage from "@/app/(features)/comparison/detail-evidence/page";
    import {JobDetail} from "@/components/jobs/job-detail";

    const root = createRoot(document.getElementById("app"));
    async function render() {
      const job = new URLSearchParams(location.search).getAll("job");
      const searchParams = Promise.resolve({job:job.length>1?job:job[0]});
      const detailIds = new URLSearchParams(location.search).getAll("jobId");
      const tree = location.pathname === "/comparison/detail-evidence"
        ? await DetailPage({searchParams:Promise.resolve({jobId:detailIds.length>1?detailIds:detailIds[0]})})
        : location.pathname === "/comparison/evidence"
        ? await EvidencePage({searchParams})
        : React.createElement(JobDetail,{id:job[0],experience:location.pathname==="/experience"});
      const feature = React.createElement(FeatureShell, null, tree);
      root.render(${strict ? "React.createElement(React.StrictMode, null, feature)" : "feature"});
    }
    window.addEventListener("popstate",render);
    void render();`,
    (request) => {
      if (request === "next/navigation" || request.startsWith("@/lib/server/"))
        return "window.postingEvidenceBoundary";
    },
    strict ? "development" : "production",
  );
}

export async function openPostingEvidenceHarness(
  page: Page,
  harness: ExtractionHarness,
  url: string,
  member = true,
) {
  await page.context().route("**/*", (route) => route.abort());
  await page.route(
    (target) =>
      [
        "/comparison/evidence",
        "/comparison/detail-evidence",
        "/jobs",
        "/experience",
      ].includes(target.pathname),
    (route) =>
      route.fulfill({
        contentType: "text/html",
        body: `<!doctype html><html lang="ko"><head><meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <link rel="stylesheet" href="/test-posting.css">
        <style>@font-face{font-family:Pretendard;src:url('/test-posting.woff2');font-weight:100 900}
        :root{--font-career-ui:Pretendard}</style></head><body><div id="app"></div>
        <script>window.process={env:{}};window.postingEvidenceBoundary={
          usePathname:()=>location.pathname,useRouter:()=>({}),useSearchParams:()=>new URLSearchParams(location.search),
          user:async()=>${member ? '({id:"test-member"})' : "null"},isGuest:()=>false,lvStatEnabled:()=>true,
          redirect:(url)=>{location.replace(url);throw Error("redirect")}
        }</script><script src="/test-posting.js"></script></body></html>`,
      }),
  );
  await page.route("**/test-posting.css", (route) =>
    route.fulfill({ contentType: "text/css", body: harness.css }),
  );
  await page.route("**/test-posting.woff2", (route) =>
    route.fulfill({
      path: path.resolve("app/fonts/PretendardVariable.woff2"),
      contentType: "font/woff2",
    }),
  );
  await page.route("**/test-posting.js", (route) =>
    route.fulfill({
      contentType: "application/javascript",
      body: harness.bundle,
    }),
  );
  await page.route("**/api/account", (route) =>
    route.fulfill({
      json: {
        user: member ? { id: "test-member", name: "시험 회원" } : null,
        guest: false,
      },
    }),
  );
  await page.goto(url);
}

type ComparisonFixture = {
  source?: "LV_STAT" | "RDS" | "NONE";
  empty?: boolean;
  simulated?: boolean;
  exampleKeywords?: boolean;
  dummyJob?: boolean;
};

export async function mockComparison(
  page: Page,
  fixture: ComparisonFixture = {},
) {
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
        items: Array.from({ length: 3 }, (_, index) => ({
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
    if (source === "NONE")
      return r.fulfill({
        status: 503,
        json: { error: "사용자 LV 저장소 미연결" },
      });
    return r.fulfill({
      headers: { "x-lv-member-checked": "1" },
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

import path from "node:path";
import type { Page } from "@playwright/test";
import {
  buildFeatureHarness,
  type ExtractionHarness,
} from "./extraction-review-harness";

export function buildPostingEvidenceHarness() {
  return buildFeatureHarness(
    `import React from "react";
    import {createRoot} from "react-dom/client";
    import {FeatureShell} from "@/components/layout/feature-shell";
    import EvidencePage from "@/app/(features)/comparison/evidence/page";
    import {JobDetail} from "@/components/jobs/job-detail";

    const root = createRoot(document.getElementById("app"));
    async function render() {
      const job = new URLSearchParams(location.search).getAll("job");
      const searchParams = Promise.resolve({job:job.length>1?job:job[0]});
      const tree = location.pathname === "/comparison/evidence"
        ? await EvidencePage({searchParams})
        : React.createElement(JobDetail,{id:job[0],experience:location.pathname==="/experience"});
      root.render(React.createElement(FeatureShell, null, tree));
    }
    window.addEventListener("popstate",render);
    void render();`,
    (request) => {
      if (request === "next/navigation" || request.startsWith("@/lib/server/"))
        return "window.postingEvidenceBoundary";
    },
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
      ["/comparison/evidence", "/jobs", "/experience"].includes(
        target.pathname,
      ),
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

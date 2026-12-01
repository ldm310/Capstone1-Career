"use client";
import { useEffect } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { LiveJobsSection } from "@/components/landing/live-jobs-section";
import { JobDetail } from "@/components/jobs/job-detail";
import { JobListRow } from "@/components/jobs/job-list-row";
import {
  isPostingRadarDemo,
  postingRadarDemoHref,
  postingRadarExamples,
} from "@/mock/posting-radar-demo";
import { studyTier } from "@/lib/study-prototype";
import {
  catalogState,
  catalogUrl,
  type CatalogState,
} from "@/lib/catalog-navigation";
export default function Jobs() {
  const params = useSearchParams();
  const router = useRouter();
  // 저장한 공고는 마이페이지로 옮겼다.
  const savedTab = params.get("tab") === "saved";
  useEffect(() => {
    if (savedTab) router.replace("/my-page");
  }, [savedTab, router]);
  const job = params.get("job");
  const demo = params.get("demo");
  const tier = studyTier(demo);
  const radarDemo = isPostingRadarDemo(demo);
  if (job)
    return <JobDetail key={`${job}:${radarDemo ? "radar" : tier}`} id={job} />;
  if (savedTab) return null;
  if (radarDemo) {
    return (
      <section aria-labelledby="radar-demo-postings" className="jobs-catalog">
        <div className="study-section-heading">
          <h2 id="radar-demo-postings">예시 채용 공고</h2>
        </div>
        <div className="public-job-grid job-list">
          {postingRadarExamples.map(({ job: example }) => (
            <JobListRow
              key={example.id}
              job={example}
              href={postingRadarDemoHref(example.id)}
              statsHref={postingRadarDemoHref(example.id, "stats")}
              comparison={null}
            />
          ))}
        </div>
      </section>
    );
  }
  const state = catalogState(new URLSearchParams(params.toString()));
  function update(patch: Partial<CatalogState>) {
    const next = {
      ...catalogState(new URLSearchParams(window.location.search)),
      ...patch,
    };
    window.history.replaceState(null, "", catalogUrl(next));
  }
  return <LiveJobsSection mode="catalog" catalog={{ state, update }} />;
}

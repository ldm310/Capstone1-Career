import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { PostingCompetencyFramework } from "@/components/jobs/posting-competency-framework";
import { DemoEvidenceSources } from "@/components/jobs/posting-radar-demo";
import {
  demoAxisLevel,
  demoOverviewLevels,
  demoPostingScore,
  postingRadarExamples,
} from "@/mock/posting-radar-demo";

export const metadata: Metadata = {
  title: "공고 적합도 테스트",
  robots: { index: false },
};

export default function PostingCompetencyTest() {
  if (process.env.NODE_ENV !== "development") notFound();

  const [{ job, axes }] = postingRadarExamples;
  const postingLevels = Object.fromEntries(
    axes.map((axis) => [axis.label, demoAxisLevel(axis)]),
  );
  const { total, max, score } = demoPostingScore(axes);
  const example = {
    ...job,
    postingCompetencies: axes.map(({ label }) => ({
      category: "필수" as const,
      name: label,
      technologies: [],
    })),
  };

  return (
    <>
      <header className="study-section-heading">
        <div>
          <h2>공고 적합도 테스트</h2>
          <p>{job.title} 예시 공고와 가상 지원자 자료</p>
        </div>
      </header>
      <PostingCompetencyFramework
        job={example}
        scores={{
          fitScore: score,
          basicLevels: demoOverviewLevels,
          postingLevels,
        }}
      >
        <section
          className="posting-preview-breakdown"
          aria-labelledby="score-breakdown"
        >
          <h4 id="score-breakdown">적합도 산정 근거</h4>
          <p>
            공고 전용 역량 {axes.length}개의 LV를 합산해 100점 기준으로
            환산했어요.
          </p>
          <p className="posting-preview-calculation">
            {total} ÷ {max} × 100 = {score}점
          </p>
          {axes.map((axis, index) => (
            <details
              key={axis.label}
              name="posting-preview-axis"
              open={index === 0}
            >
              <summary>
                <span>{axis.label}</span>
                <span className="posting-level-total">
                  LV {postingLevels[axis.label].toFixed(1)} / 5
                </span>
              </summary>
              <p className="posting-preview-requirement">
                <strong>공고 요건</strong> {axis.requirement}
              </p>
              <DemoEvidenceSources axis={axis} />
            </details>
          ))}
        </section>
      </PostingCompetencyFramework>
    </>
  );
}

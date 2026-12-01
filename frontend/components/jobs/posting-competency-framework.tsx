"use client";

import { useId, type ReactNode } from "react";
import { visibleSkillCategories } from "@/lib/skill-categories";
import type { PublicJob } from "@/types/public-job";
import { FitScore, PostingRadarChart } from "./posting-radar-chart";

type CompetencyScores = {
  fitScore: number;
  basicLevels: Readonly<Partial<Record<string, number>>>;
  postingLevels: Readonly<Partial<Record<string, number>>>;
};

function postingAxis(name: string, level: number | null) {
  const characters = Array.from(name);
  const lineLength = 10;
  const labels = [name];
  if (characters.length > lineLength) {
    const space = characters.slice(0, lineLength + 1).lastIndexOf(" ");
    const split = space >= lineLength / 2 ? space : lineLength;
    const remainder = characters.slice(split).join("").trimStart();
    const secondLine = Array.from(remainder);
    labels[0] = characters.slice(0, split).join("");
    labels.push(
      secondLine.length > lineLength
        ? `${secondLine.slice(0, lineLength - 1).join("")}…`
        : remainder,
    );
  }
  return { id: name, name, labels, level };
}

export function PostingCompetencyFramework({
  job,
  scores,
  children,
}: {
  job: PublicJob;
  scores?: CompetencyScores;
  children?: ReactNode;
}) {
  const titleId = useId();
  const competencies = job.postingCompetencies ?? [];
  const groups = (["필수", "우대"] as const)
    .map((category) => ({
      category,
      items: competencies.filter((item) => item.category === category),
    }))
    .filter(({ items }) => items.length > 0);
  const skills =
    job.postingCompetencies === undefined ? [...new Set(job.skills ?? [])] : [];
  const names = groups.length
    ? groups.flatMap(({ items }) => items.map(({ name }) => name))
    : skills;
  const basicAxes = visibleSkillCategories.map(({ code, name, label }) => ({
    id: code,
    name,
    labels: label,
    level: scores?.basicLevels[code] ?? null,
  }));
  const postingAxes = names
    .slice(0, 5)
    .map((name) => postingAxis(name, scores?.postingLevels[name] ?? null));
  const showPostingChart = postingAxes.length >= 3;
  const list = groups.length ? (
    <div className="posting-competency-groups">
      {groups.map(({ category, items }) => (
        <div className="posting-competency-group" key={category}>
          <h5>
            {category} <span>{items.length}개</span>
          </h5>
          <ul
            className="posting-competency-requirements"
            aria-label={`${category} 역량`}
          >
            {items.map(({ name, technologies }) => (
              <li key={name}>
                <strong>{name}</strong>
                {technologies.length > 0 && (
                  <small>{technologies.join(", ")}</small>
                )}
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  ) : (
    <ul
      className="posting-competency-requirements"
      aria-label="공고에서 확인한 역량"
    >
      {skills.map((skill) => (
        <li key={skill}>{skill}</li>
      ))}
    </ul>
  );

  return (
    <section
      className="personal-job-comparison posting-radar-demo posting-competency-framework"
      aria-labelledby={titleId}
    >
      <header className="posting-competency-report-header">
        <h3 id={titleId}>공고 역량</h3>
        <FitScore score={scores?.fitScore ?? null} />
      </header>
      <div className="posting-radar-demo-body">
        <div className="posting-radar-card posting-competency-primary">
          <div className="posting-competency-heading">
            <h4>공고 전용 역량</h4>
            {names.length > postingAxes.length && (
              <span>대표 {postingAxes.length}개</span>
            )}
          </div>
          {showPostingChart ? (
            <PostingRadarChart
              axes={postingAxes}
              label="공고 전용 역량 분류"
              samples={postingAxes.length}
              showScale={!!scores}
              spreadLabels
            />
          ) : names.length ? (
            list
          ) : (
            <p>이 공고에서 확인된 역량 요건이 없어요.</p>
          )}
        </div>
        <div className="posting-radar-card">
          <h4>기본 역량</h4>
          <PostingRadarChart
            axes={basicAxes}
            label="기본 역량 분류"
            samples={basicAxes.length}
            showScale={!!scores}
            spreadLabels
          />
        </div>
      </div>
      {children ??
        (showPostingChart && (
          <div className="posting-competency-list">
            <div className="posting-competency-heading">
              <h4>
                {groups.length ? "필수 및 우대 역량" : "공고에서 확인한 역량"}
              </h4>
              <span>전체 {names.length}개</span>
            </div>
            {list}
          </div>
        ))}
    </section>
  );
}

import type { AnalysisProject, AnalysisRun } from "@/types/workspace";

function sourceHref(url: string) {
  if (/^\/documents\/[\da-f-]+(?:#L\d+)?$/i.test(url)) return url;
  try {
    const parsed = new URL(url);
    if (
      parsed.origin === "https://github.com" &&
      !parsed.username &&
      !parsed.password
    )
      return parsed.href;
  } catch {
    return undefined;
  }
}

function projectsForRun(run: AnalysisRun) {
  const projects = run.projects ?? [];
  const findings = new Map(
    (run.projectFindings ?? run.findings).map((item) => [item.id, item]),
  );
  const groups = projects.map((project) => ({
    ...project,
    findings: project.findingIds.flatMap((id) => {
      const finding = findings.get(id);
      findings.delete(id);
      return finding ? [finding] : [];
    }),
  }));
  if (findings.size || !groups.length) {
    const source =
      projects[0]?.source ?? (/\.pdf$/i.test(run.title) ? "pdf" : "github");
    const fallback: AnalysisProject = {
      title: groups.length ? `${run.title} 기타 근거` : run.title,
      source,
      findingIds: [],
    };
    groups.push({ ...fallback, findings: [...findings.values()] });
  }
  return groups;
}

export function SubmittedEvidence({ runs }: { runs: AnalysisRun[] }) {
  if (!runs.length) return null;
  const projects = runs.flatMap((run) =>
    projectsForRun(run).map((project, index) => ({
      ...project,
      key: `${run.id}:${index}`,
      simulated: run.simulated,
    })),
  );
  return (
    <section
      className="analysis-submitted-evidence"
      aria-label="프로젝트별 분석"
    >
      <h3>프로젝트별 분석</h3>
      {projects.map((project, index) => (
        <details key={project.key} name="analysis-projects" open={index === 0}>
          <summary>
            <span className="analysis-project-name">{project.title}</span>
            <small>
              {project.source === "pdf" ? "PDF" : "GitHub"}, 근거{" "}
              {project.findings.length}건{project.simulated ? " (예시)" : ""}
            </small>
          </summary>
          <dl className="analysis-project-facts">
            <div>
              <dt>프로젝트 개요</dt>
              <dd>{project.description || "자료에 개요가 없어요."}</dd>
            </div>
            <div>
              <dt>
                {project.source === "pdf" ? "PDF에 기재된 역할" : "담당 역할"}
              </dt>
              <dd>{project.role || "역할을 확인할 수 있는 자료가 없어요."}</dd>
            </div>
            {!!project.tasks?.length && (
              <div>
                <dt>담당 작업</dt>
                <dd>
                  <ul>
                    {project.tasks.map((task) => (
                      <li key={task}>{task}</li>
                    ))}
                  </ul>
                </dd>
              </div>
            )}
          </dl>
          {project.findings.length ? (
            <>
              <h4 className="analysis-project-findings-title">역량 근거</h4>
              <ul className="analysis-project-findings">
                {project.findings.map((finding) => {
                  const href = sourceHref(finding.url);
                  const assessment = finding.assessment;
                  const source = finding.sourcePage
                    ? `${finding.title}, ${finding.sourcePage}쪽`
                    : finding.title;
                  return (
                    <li key={finding.id}>
                      <div className="analysis-finding-heading">
                        <strong>{finding.skill}</strong>
                        <span>
                          {assessment
                            ? `${assessment.points} / ${assessment.maxPoints}점`
                            : "점수 미산정"}
                        </span>
                      </div>
                      {assessment && <p>{assessment.reason}</p>}
                      {finding.quote && (
                        <blockquote>{finding.quote}</blockquote>
                      )}
                      {href ? (
                        <a
                          href={href}
                          target="_blank"
                          rel="noopener noreferrer"
                        >
                          {source}
                        </a>
                      ) : (
                        <span className="analysis-finding-source">
                          {source}
                        </span>
                      )}
                    </li>
                  );
                })}
              </ul>
            </>
          ) : (
            <p>이 자료에서 확인된 역량 근거가 없어요.</p>
          )}
        </details>
      ))}
    </section>
  );
}

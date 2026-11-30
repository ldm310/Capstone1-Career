import type { AnalysisRun } from "@/types/workspace";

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

export function SubmittedEvidence({ runs }: { runs: AnalysisRun[] }) {
  if (!runs.length) return null;
  return (
    <section
      className="analysis-submitted-evidence"
      aria-label="이번 자료에서 찾은 근거"
    >
      <h3>이번 자료에서 찾은 근거</h3>
      {runs.map((run, index) => (
        <details key={run.id} open={index === 0}>
          <summary>
            {run.title}{" "}
            <span>
              {run.findings.length}건{run.simulated ? " (검수용)" : ""}
            </span>
          </summary>
          {run.findings.length ? (
            <ul>
              {run.findings.map((finding) => {
                const href = sourceHref(finding.url);
                return (
                  <li key={finding.id}>
                    <strong>{finding.skill}</strong>
                    {href ? (
                      <a href={href} target="_blank" rel="noopener noreferrer">
                        {finding.title}
                      </a>
                    ) : (
                      <span>{finding.title}</span>
                    )}
                    {finding.quote && <blockquote>{finding.quote}</blockquote>}
                  </li>
                );
              })}
            </ul>
          ) : (
            <p>이 자료에서 확인된 역량 근거가 없어요.</p>
          )}
        </details>
      ))}
    </section>
  );
}

import type { AnalysisProject, Finding } from "@/types/workspace";
import { extract } from "./analyze";

const projectTitle =
  /^(?:프로젝트(?:\s*(?:명|이름))?|project(?:\s+name)?)\s*[:：]\s*(.+)$/i;
const description =
  /^(?:프로젝트\s*(?:개요|설명|소개)|개요|설명|description|overview)\s*[:：]\s*(.+)$/i;
const role =
  /^(?:담당\s*(?:역할|업무)|역할|기여(?:\s*내용)?|role|contribution)\s*[:：]\s*(.+)$/i;
const section =
  /^(?:학력|경력(?:\s*사항)?|자격증|교육|기술\s*스택|기술\s*역량|수상\s*내역|자기\s*소개|education|experience|skills|certifications)\s*[:：]?$/i;
export const pdfPageJoiner = "-- page_number of total_number --";

export function analyzePdfProjects(
  text: string,
  filename: string,
  url: string,
  type: Finding["type"],
) {
  const lines = text.split("\n");
  const pages = lines.flatMap((line, index) => {
    const match = line.trim().match(/^-- (\d+) of \d+ --$/);
    return match ? [{ end: index + 1, page: Number(match[1]) }] : [];
  });
  const withPage = (finding: Finding): Finding => {
    const line = Number(finding.url.split("#L").at(-1));
    const page = pages.find(({ end }) => line < end)?.page;
    return page === undefined ? finding : { ...finding, sourcePage: page };
  };
  const projects: AnalysisProject[] = [];
  const findings: Finding[] = [];
  let current: { project: AnalysisProject; start: number } | undefined;

  function finish(end: number) {
    if (!current) return;
    const { project, start } = current;
    const matches = extract(
      lines.slice(start, end).join("\n"),
      filename,
      url,
      type,
      start,
    ).map(withPage);
    project.findingIds = matches.map(({ id }) => id);
    findings.push(...matches);
    projects.push(project);
    current = undefined;
  }

  for (const [index, raw] of lines.entries()) {
    const line = raw.trim().replace(/^(?:[•·-]|\d+[.)])\s+/, "");
    const title = line.match(projectTitle)?.[1]?.trim();
    if (title || section.test(line)) finish(index);
    if (title) {
      current = {
        start: index + 1,
        project: { title, source: "pdf", findingIds: [] },
      };
    } else if (current) {
      const detail = line.match(description)?.[1]?.trim();
      const contribution = line.match(role)?.[1]?.trim();
      if (detail) current.project.description ??= detail;
      if (contribution) current.project.role ??= contribution;
    }
  }
  finish(lines.length);

  const documentFindings = extract(text, filename, url, type).map(withPage);
  if (!projects.length) return { findings: documentFindings };

  const assigned = new Set(findings.map((item) => `${item.skill}:${item.url}`));
  const other = documentFindings.filter(
    (item) => !assigned.has(`${item.skill}:${item.url}`),
  );
  return {
    projects,
    findings: documentFindings,
    projectFindings: [...findings, ...other],
  };
}

import { AnalysisFlow } from "@/components/analysis/analysis-flow";
import { GithubLvAnalysis } from "@/components/analysis/github-lv-analysis";
import { AnalysisCompletion } from "@/components/analysis/analysis-completion";
import { MemberEvidencePreview } from "@/components/analysis/member-evidence";
import "../../analysis.css";

export default async function Page({
  searchParams,
}: {
  searchParams: Promise<{ demo?: string | string[] }>;
}) {
  if (
    process.env.NODE_ENV === "development" &&
    (await searchParams).demo === "radar"
  ) {
    const { demoMemberEvidence } = await import("@/mock/analysis-report-demo");
    return (
      <AnalysisCompletion count={demoMemberEvidence.repositoriesAnalyzed}>
        <MemberEvidencePreview evidence={demoMemberEvidence} showChart />
      </AnalysisCompletion>
    );
  }
  return (
    <AnalysisFlow>
      <GithubLvAnalysis />
    </AnalysisFlow>
  );
}

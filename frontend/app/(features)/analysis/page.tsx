import { AnalysisFlow } from "@/components/analysis/analysis-flow";
import { GithubLvAnalysis } from "@/components/analysis/github-lv-analysis";
import { MemberEvidencePreview } from "@/components/analysis/member-evidence";
import "../../analysis.css";
import "../../member-evidence.css";

export default async function Page({
  searchParams,
}: {
  searchParams: Promise<{ demo?: string | string[] }>;
}) {
  if (
    process.env.NODE_ENV === "development" &&
    (await searchParams).demo === "radar"
  ) {
    const { demoBasicLvEvidence } = await import("@/mock/basic-lv-evidence");
    return <MemberEvidencePreview evidence={demoBasicLvEvidence} />;
  }
  return (
    <>
      <GithubLvAnalysis />
      <AnalysisFlow />
    </>
  );
}

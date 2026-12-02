import { user, isGuest, workspace } from "@/lib/server/store";
import { AnalysisFlow } from "@/components/analysis/analysis-flow";
import { ComparisonTutorial } from "@/components/jobs/comparison-tutorial";
import "../../analysis.css";
import "../../member-evidence.css";
import "./tutorial.css";

export default async function Page() {
  const current = await user();
  if (!current || isGuest(current.id)) return <ComparisonTutorial />;
  const savedPdfCount = workspace(current.id).documents.filter((document) =>
    /\.pdf$/i.test(document.name),
  ).length;
  return <AnalysisFlow preferSavedResult savedPdfCount={savedPdfCount} />;
}

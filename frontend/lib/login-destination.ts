import {
  analysisEvidenceHref,
  detailEvidenceHref,
  evidenceHref,
  evidenceJobId,
} from "./lv-evidence-navigation";

// Only app page destinations are allowed. Never redirect to an external origin/API.
export function loginDestination(value: string | null | undefined): string {
  if (
    !value ||
    value.length > 3000 ||
    !value.startsWith("/") ||
    value.startsWith("//") ||
    /[\\\u0000-\u001f\u007f]/.test(value)
  )
    return "/analysis";
  try {
    const url = new URL(value, "https://career.invalid");
    if (url.origin !== "https://career.invalid") return "/analysis";
    if (url.pathname === analysisEvidenceHref) return analysisEvidenceHref;
    if (url.pathname === "/comparison/detail-evidence") {
      const id = evidenceJobId(url.searchParams.getAll("jobId"));
      return id ? detailEvidenceHref(id) : "/comparison";
    }
    if (url.pathname === "/comparison/evidence") {
      const jobs = url.searchParams.getAll("job");
      if (jobs.length === 0) return url.pathname;
      const id = evidenceJobId(jobs);
      return id ? evidenceHref(id) : "/comparison";
    }
    return ["/jobs", "/analysis", "/comparison", "/my-page"].includes(
      url.pathname,
    )
      ? url.pathname + url.search
      : "/analysis";
  } catch {
    return "/analysis";
  }
}
export function signInUrl(destination: string) {
  return (
    "/sign-in?" + new URLSearchParams({ next: loginDestination(destination) })
  );
}

"use client";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { comparisonHref, evidenceJobId } from "@/lib/lv-evidence-navigation";
import { Header } from "./header";
import {
  featureSections,
  selectedSectionTab,
  type FeatureSection,
} from "@/lib/feature-sections";
export function FeatureShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname(),
    params = useSearchParams();
  const isJobTest =
    process.env.NODE_ENV === "development" && pathname === "/jobs/test";
  const section =
    (Object.keys(featureSections) as FeatureSection[]).find(
      (key) => featureSections[key].path === pathname,
    ) || (isJobTest ? "jobs" : "skills");
  const info = featureSections[section],
    tab = selectedSectionTab(section, params.get("tab"));
  const evidenceParent =
    section === "analysisEvidence"
      ? {
          href:
            process.env.NODE_ENV === "development" &&
            params.get("demo") === "radar"
              ? "/analysis?demo=radar"
              : "/analysis",
          title: "분석",
          back: "분석 결과로",
        }
      : section === "evidence"
        ? {
            href: comparisonHref(evidenceJobId(params.getAll("job"))),
            title: "역량 비교",
            back: "비교 화면으로",
          }
        : null;
  const isJobDetail =
    (section === "jobs" && !!params.get("job")) ||
    section === "experience" ||
    isJobTest;
  return (
    <div
      className={`feature-site sky-home${isJobDetail ? " is-job-detail" : ""}`}
    >
      <a className="skip-link" href="#feature-content">
        본문으로 바로가기
      </a>
      <Header />
      <main id="feature-content" className="feature-content home-width">
        {!isJobDetail && (
          <div className="feature-breadcrumb">
            <Link href="/">홈</Link>
            <span aria-hidden="true">/</span>
            {evidenceParent && (
              <>
                <Link href={evidenceParent.href}>{evidenceParent.title}</Link>
                <span aria-hidden="true">/</span>
              </>
            )}
            <span>{info.title}</span>
          </div>
        )}
        {isJobDetail ? (
          <h1 className="sr-only">채용 공고 상세</h1>
        ) : (
          <header
            className={
              evidenceParent
                ? "feature-page-heading evidence-page-heading"
                : "feature-page-heading"
            }
          >
            <span>CAREER</span>
            <h1>{info.title}</h1>
            <p>{info.description}</p>
            {evidenceParent && (
              <Link className="evidence-back" href={evidenceParent.href}>
                <span aria-hidden="true">←</span> {evidenceParent.back}
              </Link>
            )}
          </header>
        )}
        {info.tabs.length > 1 && (
          <nav className="feature-tabs" aria-label={`${info.title} 하위 메뉴`}>
            {info.tabs.map(([key, label], index) => (
              <Link
                key={key}
                href={index === 0 ? info.path : `${info.path}?tab=${key}`}
                aria-current={tab === key ? "page" : undefined}
              >
                {label}
              </Link>
            ))}
          </nav>
        )}
        <div className="feature-body" key={tab}>
          {children}
        </div>
      </main>
      <footer className="home-footer home-width">
        <Link href="/">Career</Link>
      </footer>
    </div>
  );
}

"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { LoadingSpinner } from "@/components/shared/loading-spinner";
import { signInUrl } from "@/lib/login-destination";
import type { AppliedJob } from "@/types/job-application";

type State =
  | { status: "loading" | "sign-in" | "error" }
  | { status: "ready"; jobs: AppliedJob[] };
const appliedDate = new Intl.DateTimeFormat("ko-KR", {
  dateStyle: "medium",
  timeZone: "Asia/Seoul",
});

export function AppliedJobsPanel() {
  const [state, setState] = useState<State>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const publish = (next: State) => {
      if (!controller.signal.aborted) setState(next);
    };
    fetch("/api/job-applications", { signal: controller.signal })
      .then(async (response) => {
        if (response.status === 401) publish({ status: "sign-in" });
        else if (!response.ok) publish({ status: "error" });
        else publish({ status: "ready", jobs: (await response.json()).jobs });
      })
      .catch(() => publish({ status: "error" }));
    return () => controller.abort();
  }, [attempt]);

  if (state.status === "loading") return <LoadingSpinner inline />;
  if (state.status === "sign-in")
    return (
      <div className="mypage-empty">
        <p>로그인하면 지원 기록을 볼 수 있어요.</p>
        <Link className="cta" href={signInUrl("/my-page?tab=applied")}>
          로그인
        </Link>
      </div>
    );
  if (state.status === "error")
    return (
      <div className="mypage-empty" role="alert">
        <p>지원 기록을 불러오지 못했어요.</p>
        <button
          type="button"
          className="career-primary"
          onClick={() => {
            setState({ status: "loading" });
            setAttempt(attempt + 1);
          }}
        >
          다시 시도
        </button>
      </div>
    );
  if (state.status !== "ready") return null;
  if (!state.jobs.length)
    return (
      <div className="mypage-empty">
        <p>지원한 공고가 없어요.</p>
        <Link className="cta" href="/jobs">
          공고 보러 가기
        </Link>
      </div>
    );

  return (
    <section aria-labelledby="applied-title">
      <h2 className="mypage-count" id="applied-title">
        지원한 공고 <b>{state.jobs.length}</b>
      </h2>
      <ul className="mypage-jobs">
        {state.jobs.map((job) => (
          <li key={job.id} className={job.available ? "card-click" : undefined}>
            <div className="mypage-job-main">
              <small>{job.company}</small>
              <h3>
                {job.available ? (
                  <Link
                    className="card-link"
                    href={`/jobs?job=${encodeURIComponent(job.id)}`}
                  >
                    {job.title}
                  </Link>
                ) : (
                  job.title
                )}
              </h3>
              <p>
                <time dateTime={job.appliedAt}>
                  {appliedDate.format(new Date(job.appliedAt))}
                </time>{" "}
                지원
              </p>
            </div>
            <div className="mypage-job-side">
              <b className={`job-dday${job.closed ? " is-closed" : ""}`}>
                {job.closed ? "마감" : "지원 완료"}
              </b>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

import { Check } from "lucide-react";
import {
  analysisProgress,
  type AnalysisProgressInput,
} from "@/lib/lv-stat/analysis-progress";

const statusText = {
  complete: "완료",
  current: "진행 중",
  paused: "대기 중",
  confirming: "확인 중",
  waiting: "대기",
};

function QuotaWait() {
  return (
    <div className="github-progress-quota">
      <span>호출 한도 대기</span>
      <span
        className="github-progress-bar is-striped"
        role="progressbar"
        aria-label="호출 한도 대기"
      />
    </div>
  );
}

export function GithubAnalysisProgress({
  input,
}: {
  input: AnalysisProgressInput;
}) {
  const { steps, unassignedQuota } = analysisProgress(input);
  const current = steps.find(
    (step) => step.state !== "complete" && step.state !== "waiting",
  );
  let announcement =
    input.mode === "pending" ? "분석 요청 확인 중" : "분석 대기 중";
  if (current) announcement = `${current.label} ${statusText[current.state]}`;
  if (unassignedQuota || current?.state === "paused")
    announcement += ", 호출 한도 대기";
  return (
    <>
      <span className="sr-only" role="status">
        {announcement}
      </span>
      <ol
        className="github-progress-steps"
        role="list"
        aria-label="GitHub 분석 단계"
      >
        {steps.map(({ label, state, percent }, index) => (
          <li
            key={label}
            data-state={state}
            aria-current={label === current?.label ? "step" : undefined}
          >
            <span className="github-progress-marker" aria-hidden="true">
              {state === "complete" ? (
                <Check size={17} strokeWidth={3} />
              ) : state === "waiting" ? (
                index + 1
              ) : null}
            </span>
            <span className="github-progress-label">{label}</span>
            <span
              className={`github-progress-bar${percent === null && state !== "waiting" ? " is-striped" : ""}`}
              role="progressbar"
              aria-label={label}
              aria-valuenow={percent ?? undefined}
              aria-valuetext={percent === null ? statusText[state] : undefined}
            >
              {percent !== null && (
                <span
                  className="github-progress-fill"
                  style={{ width: `${percent}%` }}
                />
              )}
            </span>
            <span className="github-progress-status">{statusText[state]}</span>
            {state === "paused" && <QuotaWait />}
          </li>
        ))}
      </ol>
      {unassignedQuota && <QuotaWait />}
    </>
  );
}

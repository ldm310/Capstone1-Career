import type { LvJob, LvJobStage } from "@/types/lv-stat";

export interface AnalysisProgressInput {
  job: LvJob | null;
  mode: "pending" | "job" | "computing" | "settling";
}

const stages = [
  { stage: "레포 찾기", label: "레포 찾기" },
  { stage: "레포 받기", label: "코드 받기" },
  { stage: "색인", label: "기여 코드 확인" },
  { stage: "규칙 적용", label: "역량 규칙 적용" },
  { stage: "계산", label: "기본 LV 계산" },
  { stage: "기술별 계산", label: "기술별 LV 계산" },
] as const satisfies readonly { stage: LvJobStage; label: string }[];

type CurrentState = "current" | "paused" | "confirming";
interface ProgressStep {
  label: string;
  state: CurrentState | "complete" | "waiting";
  percent: number | null;
}

function validCount(
  count: LvJob["progress"],
): count is NonNullable<LvJob["progress"]> {
  return (
    count != null &&
    Number.isSafeInteger(count.done) &&
    Number.isSafeInteger(count.total) &&
    count.total > 0 &&
    count.done >= 0 &&
    count.done <= count.total
  );
}

export function analysisProgress({ job, mode }: AnalysisProgressInput) {
  let stage: LvJobStage | undefined;
  let state: CurrentState = "current";
  let percent: number | null = null;
  if (job?.status === "done" && (mode === "computing" || mode === "settling")) {
    stage = "기술별 계산";
    if (mode === "settling") state = "confirming";
  } else if (mode !== "pending" && job?.status === "running") {
    const count = job.progress;
    stage = job.stage;
    const hasCount = validCount(count);
    if (hasCount) percent = (count.done / count.total) * 100;
    if (stage === "GitHub 호출 한도 대기") {
      // 작업자가 저장한 null은 레포 찾기, 미처리 레포가 남은 건수는 색인 중의 대기다.
      state = "paused";
      stage = undefined;
      if (count === null) stage = "레포 찾기";
      else if (hasCount && count.done < count.total) stage = "색인";
    }
  }

  const current = stages.findIndex((step) => step.stage === stage);
  return {
    steps: stages.map<ProgressStep>(({ label }, index) => ({
      label,
      state:
        index < current ? "complete" : index === current ? state : "waiting",
      percent: index < current ? 100 : index === current ? percent : null,
    })),
    unassignedQuota: state === "paused" && current === -1,
  };
}

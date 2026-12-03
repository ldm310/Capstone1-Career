import { expect, test } from "@playwright/test";
import {
  analysisProgress,
  type AnalysisProgressInput,
} from "@/lib/lv-stat/analysis-progress";
import type { LvJob, LvJobStage } from "@/types/lv-stat";

const stages: LvJobStage[] = [
  "레포 찾기",
  "레포 받기",
  "색인",
  "규칙 적용",
  "계산",
  "기술별 계산",
];
const labels = [
  "레포 찾기",
  "코드 받기",
  "기여 코드 확인",
  "역량 규칙 적용",
  "기본 LV 계산",
  "기술별 LV 계산",
];
function job(
  stage?: LvJobStage,
  progress?: LvJob["progress"],
  status: LvJob["status"] = "running",
): LvJob {
  return {
    id: "synthetic-job",
    namespace: "test",
    subjectId: "synthetic-member",
    login: "synthetic-user",
    input: "https://github.com/synthetic-user",
    createdAt: "2026-01-01T00:00:00Z",
    status,
    stage,
    progress,
  };
}
const model = (
  job: LvJob | null,
  mode: AnalysisProgressInput["mode"] = "job",
) => analysisProgress({ job, mode });
const invalid = [
  { done: 0, total: 0 },
  { done: -1, total: 5 },
  { done: 1.5, total: 5 },
  { done: 1, total: 2.5 },
  { done: 6, total: 5 },
  { done: 0, total: Number.MAX_SAFE_INTEGER + 1 },
  { done: NaN, total: Infinity },
  { done: "1", total: 5 },
  {},
  [],
  false,
] as LvJob["progress"][];

test("each stage has its own counter and only preceding stages are complete", () => {
  for (const [index, stage] of stages.entries()) {
    for (const done of [0, 3, 5]) {
      const progress = model(job(stage, { done, total: 5 }));
      expect(progress.steps.map((step) => step.label)).toEqual(labels);
      expect(progress.steps.map((step) => step.state)).toEqual(
        labels.map((_, i) =>
          i < index ? "complete" : i === index ? "current" : "waiting",
        ),
      );
      expect(progress.steps.map((step) => step.percent)).toEqual(
        labels.map((_, i) =>
          i < index ? 100 : i === index ? done * 20 : null,
        ),
      );
    }
  }
});

test("unknown throughput stays indeterminate and never supplies a width or value", () => {
  for (const count of [null, undefined, ...invalid]) {
    expect(model(job("색인", count)).steps[2]).toMatchObject({
      state: "current",
      percent: null,
    });
  }
});

test("discovery and indexing quota waits are reconstructed from the worker's stored counters", () => {
  const quota = (count?: LvJob["progress"]) =>
    model(job("GitHub 호출 한도 대기", count));
  expect(quota(null).steps[0]).toMatchObject({
    state: "paused",
    percent: null,
  });
  for (const done of [0, 3]) {
    expect(quota({ done, total: 5 }).steps[2]).toMatchObject({
      state: "paused",
      percent: done * 20,
    });
  }
  for (const count of [undefined, { done: 5, total: 5 }, ...invalid]) {
    const wait = quota(count);
    expect(wait.unassignedQuota).toBe(true);
    expect(
      wait.steps.every(
        (step) => step.state === "waiting" && step.percent === null,
      ),
    ).toBe(true);
  }
});

test("receipt, queue and unknown stages do not carry over earlier work", () => {
  const old = { done: 3, total: 5 };
  for (const input of [
    model(null, "pending"),
    model(job("끝", old, "done"), "pending"),
    model(job("분석 재개 대기", old, "queued")),
    model(job("GitHub 호출 한도 대기", old, "queued")),
    model(job("색인", old, "queued")),
    model(job("분석 재개 대기", old)),
    model(job(undefined, old)),
    model(job("unknown" as LvJobStage, old)),
    model(job("실패", old, "failed")),
  ]) {
    expect(input.unassignedQuota).toBe(false);
    expect(
      input.steps.every(
        (step) => step.state === "waiting" && step.percent === null,
      ),
    ).toBe(true);
  }
});

test("legacy calculation and confirmation stay on the last step of a finished job", () => {
  const finished = job("끝", { done: 5, total: 5 }, "done");
  for (const mode of ["computing", "settling"] as const) {
    const { steps } = model(finished, mode);
    expect(steps.slice(0, -1).every((step) => step.state === "complete")).toBe(
      true,
    );
    expect(steps[5]).toMatchObject({
      state: mode === "settling" ? "confirming" : "current",
      percent: null,
    });
  }
  // 다른 요청의 응답이 도착해도 현재 추적 중인 running 작업을 끝났다고 보지 않는다.
  expect(
    model(job("레포 받기", { done: 2, total: 5 }), "settling").steps[1],
  ).toMatchObject({ state: "current", percent: 40 });
});
